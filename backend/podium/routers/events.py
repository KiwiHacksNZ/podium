import random
from secrets import token_urlsafe
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel
from slugify import slugify
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession
from sqlalchemy.orm import selectinload

from podium.config import settings
from podium.routers.auth import get_current_user
from podium.db.postgres import (
    User,
    Event,
    EventPublic,
    Project,
    ProjectPublic,
    Vote,
    VoteAuditLog,
    get_session,
    get_ro_session,
    scalar_one_or_none,
    scalar_all,
)
from podium.constants import BAD_AUTH, BAD_ACCESS, MAX_RANK, Slug, EventPhase
from podium.cache import cache_get, cache_set, cache_delete
from podium.db.postgres.queries import (
    get_active_event,
    get_current_series_slug,
    list_active_events,
    series_names,
)

router = APIRouter(prefix="/events", tags=["events"])


class UserEvents(BaseModel):
    attending_events: list[EventPublic]


class PastEvent(EventPublic):
    series: str
    series_name: str


class CreateVotes(BaseModel):
    """Ranked ballot: list order is the ranking — projects[0] is the first choice."""

    projects: list[UUID]
    event: UUID


def serialize_projects(projects: list[Project]) -> list[dict]:
    """Serialise projects into the exact shape the leaderboard cache stores.

    `mode="json"` is load-bearing. A plain `model_dump()` leaves UUIDs and
    datetimes as Python objects; `json.dumps` inside `cache_set` then raises
    TypeError, `cache_set` catches it and logs a warning nobody reads, and the
    cache silently never populates — which is exactly what happened in
    production until this was found under load. It also makes a cache miss
    return the same shape as a cache hit, which is JSON-decoded.
    """
    return [ProjectPublic.model_validate(p).model_dump(mode="json") for p in projects]


def request_ip(request: Request) -> str:
    forwarded_for = request.headers.get("x-forwarded-for", "")
    if forwarded_for:
        return forwarded_for.split(",", 1)[0].strip()[:255]
    if request.client:
        return request.client.host[:255]
    return ""


@router.get("/official")
async def list_official_events(
    session: Annotated[AsyncSession, Depends(get_ro_session)],
) -> list[EventPublic]:
    """List all official events for the current series (flagship + satellites)."""
    active_series = await get_current_series_slug(session)
    if not active_series:
        return []

    all_events = await list_active_events(session, selectinload(Event.projects))

    official_events = [
        EventPublic.model_validate(e)
        for e in all_events
        if active_series in e.feature_flags_list
        and e.phase != EventPhase.HIDDEN
        and not e.is_past
    ]

    return official_events


@router.get("/past")
async def list_past_events(
    session: Annotated[AsyncSession, Depends(get_ro_session)],
) -> list[PastEvent]:
    """List events their organizers have marked as past, sorted by series."""
    all_events = await list_active_events(session, selectinload(Event.projects))
    names = await series_names(session)

    def series_of(e: Event) -> str:
        # Prefer a flag that names a known series; else the first flag
        flags = e.feature_flags_list
        return next((f for f in flags if f in names), flags[0] if flags else "")

    past = []
    for e in all_events:
        if not e.is_past or e.phase == EventPhase.HIDDEN:
            continue
        series = series_of(e)
        past.append(
            PastEvent(
                **EventPublic.model_validate(e).model_dump(),
                series=series,
                series_name=names.get(series, series),
            )
        )
    return sorted(past, key=lambda e: (e.series == "", e.series_name.lower(), e.name))


@router.get("/{event_id}")
async def get_event_endpoint(
    event_id: Annotated[UUID, Path(title="Event ID")],
    session: Annotated[AsyncSession, Depends(get_ro_session)],
) -> EventPublic:
    """Get a public event by its ID."""
    event = await get_active_event(session, event_id, selectinload(Event.projects))
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")
    return EventPublic.model_validate(event)


@router.get("/")
async def get_attending_events(
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> UserEvents:
    """Get events the current user attends."""
    stmt = (
        select(User)
        .where(User.id == user.id)
        .options(
            selectinload(User.events_attending).selectinload(Event.projects),
        )
    )
    u = await scalar_one_or_none(session, stmt)
    if not u:
        raise BAD_AUTH
    return UserEvents(
        attending_events=[EventPublic.model_validate(e) for e in u.events_attending],
    )


@router.post("/{event_id}/attend")
async def attend_event(
    event_id: Annotated[UUID, Path(title="Event ID")],
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
):
    """Attend an official event by ID."""
    active_series = await get_current_series_slug(session)
    if not active_series:
        raise HTTPException(status_code=400, detail="No active event series configured")

    stmt = (
        select(Event)
        .where(Event.id == event_id)
        .options(selectinload(Event.attendees), selectinload(Event.projects))
    )
    event = await scalar_one_or_none(session, stmt)
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")

    if active_series not in event.feature_flags_list:
        raise HTTPException(
            status_code=400,
            detail=f"Event is not part of the active series (expected {active_series!r} in {event.feature_flags_list!r})",
        )

    if user in event.attendees:
        return {"message": "Already attending this event", "event_id": str(event.id)}

    event.attendees.append(user)
    await session.commit()

    return {"message": "Successfully joined event", "event_id": str(event.id)}


@router.post("/vote")
async def vote(
    request: Request,
    votes: CreateVotes,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
):
    """Cast a ranked ballot. Position in `projects` is the rank: first entry is the
    voter's first choice (worth the most points), and so on."""
    stmt = (
        select(Event)
        .where(Event.id == votes.event)
        .options(selectinload(Event.attendees), selectinload(Event.projects))
    )
    event = await scalar_one_or_none(session, stmt)
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")

    if user not in event.attendees:
        raise BAD_ACCESS

    if not event.voting_open:
        raise HTTPException(status_code=403, detail="Voting is not open for this event")

    # Dedupe project IDs to prevent voting for same project twice in one request
    unique_project_ids = list(dict.fromkeys(votes.projects))

    if len(unique_project_ids) > MAX_RANK:
        raise HTTPException(
            status_code=400,
            detail=f"A ballot can rank at most {MAX_RANK} projects",
        )

    # Once judging has produced finalists, only they are on the ballot.
    finalist_ids = {p.id for p in event.projects if p.is_finalist}
    if finalist_ids and not finalist_ids.issuperset(unique_project_ids):
        raise HTTPException(
            status_code=400, detail="Only finalist projects can be ranked"
        )

    existing_votes = await scalar_all(
        session,
        select(Vote).where(Vote.event_id == event.id, Vote.voter_id == user.id),
    )

    # Check total votes (existing + new) doesn't exceed limit
    if len(existing_votes) + len(unique_project_ids) > event.max_votes_per_user:
        remaining = event.max_votes_per_user - len(existing_votes)
        raise HTTPException(
            status_code=400,
            detail=f"Cannot vote for {len(unique_project_ids)} projects. You have {remaining} vote(s) remaining.",
        )

    next_rank = len(existing_votes) + 1
    for project_id in unique_project_ids:
        stmt = (
            select(Project)
            .where(Project.id == project_id)
            .with_for_update(read=True)  # Serialize eligibility checks with team edits
            .options(selectinload(Project.collaborators))
        )
        project = await scalar_one_or_none(session, stmt)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        if project.event_id != event.id or project.is_draft:
            raise HTTPException(status_code=400, detail="Project is not in the event")

        already_voted = await scalar_one_or_none(
            session,
            select(Vote).where(
                Vote.voter_id == user.id,
                Vote.event_id == event.id,
                Vote.project_id == project_id,
            ),
        )
        if already_voted:
            raise HTTPException(
                status_code=400, detail="User has already voted for this project"
            )

        if user.id == project.owner_id or user in project.collaborators:
            raise HTTPException(
                status_code=403, detail="User cannot vote for their own project"
            )

        vote = Vote(
            voter_id=user.id,
            project_id=project_id,
            event_id=event.id,
            rank=next_rank,
            ip_address=request_ip(request),
            user_agent=request.headers.get("user-agent", "")[:500],
        )
        session.add(vote)
        next_rank += 1
        session.add(
            VoteAuditLog(
                voter_id=user.id,
                actor_id=user.id,
                project_id=project_id,
                event_id=event.id,
                vote_id=vote.id,
                action="create",
                ip_address=vote.ip_address,
                user_agent=vote.user_agent,
            )
        )

    await session.commit()
    # Invalidate cached leaderboard so next request reflects the new votes
    await cache_delete(f"leaderboard:{event.id}")
    return {"message": "Votes recorded"}


@router.get("/{event_id}/projects", response_model=list[ProjectPublic])
async def get_event_projects(
    event_id: Annotated[UUID, Path(title="Event ID")],
    leaderboard: Annotated[bool, Query(description="Sort by points if true")],
    session: Annotated[AsyncSession, Depends(get_ro_session)],
    all_projects: Annotated[
        bool, Query(description="Include non-finalists while voting is open")
    ] = False,
) -> list[ProjectPublic]:
    """Get projects for an event. During voting, only finalists are returned once an
    organizer has locked them in, unless all_projects is set (e.g. the showcase).
    Leaderboard results are cached for 30s."""
    event = await session.get(Event, event_id)
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")

    if leaderboard:
        if event.phase != EventPhase.CLOSED:
            raise HTTPException(
                status_code=403,
                detail="Leaderboard is only available after voting closes",
            )

        # Serve from cache if available (30s TTL is fine for leaderboards)
        # Only the default (finalists-during-voting) view is cached, so the
        # existing leaderboard:{id} invalidations stay correct
        cache_key = f"leaderboard:{event_id}"
        if not all_projects:
            cached = await cache_get(cache_key)
            if cached is not None:
                return cached

    loads = [
        selectinload(Project.votes),
        selectinload(Project.owner),
        selectinload(Project.collaborators),
    ]
    if leaderboard:
        loads.append(selectinload(Project.judge_scores))
    projects = await scalar_all(
        session,
        select(Project)
        .where(Project.event_id == event_id, Project.is_draft.is_(False))
        .options(*loads),
    )

    # Finalist-only is a ballot concern: it shapes what attendees can rank during
    # the voting phase. Results are served after it, so they list everyone.
    # The phase, not voting_open, decides: organizers open and close the voting
    # round freely within the phase, and the ballot keeps its shape throughout.
    voting_phase = event.phase == EventPhase.VOTING or event.voting_open
    if (
        not leaderboard
        and not all_projects
        and voting_phase
        and any(p.is_finalist for p in projects)
    ):
        projects = [p for p in projects if p.is_finalist]

    if leaderboard:
        projects.sort(key=lambda p: p.leaderboard_key, reverse=True)
        # Celebrate the judges' favourite alongside the popular vote. Only the
        # flag goes public; judge scores stay with judges and organizers.
        top_judge_score = max(
            (p.judge_score for p in projects if p.judge_count > 0), default=None
        )
        result = [
            row | {"judges_pick": p.judge_count > 0 and p.judge_score == top_judge_score}
            for p, row in zip(projects, serialize_projects(projects), strict=True)
        ]
        if not all_projects:
            await cache_set(cache_key, result, ttl=30)
        return result  # type: ignore[return-value]
    else:
        random.shuffle(projects)

    return [ProjectPublic.model_validate(p) for p in projects]


@router.get("/id/{slug}", response_model=str)
async def get_at_id(
    slug: Annotated[Slug, Path(title="Event Slug")],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> str:
    """Get an event's ID by its slug."""
    event = await scalar_one_or_none(session, select(Event).where(Event.slug == slug))
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")
    return str(event.id)


# =============================================================================
# TEST-ONLY ENDPOINTS
# =============================================================================


class TestEventCreate(BaseModel):
    """Request body for creating a test event."""

    name: str
    description: str = ""


@router.post("/test/create")
async def create_test_event(
    event_data: TestEventCreate,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> EventPublic:
    """Create a test event. Only available when enable_test_endpoints is true."""
    if not getattr(settings, "enable_test_endpoints", False):
        raise HTTPException(status_code=404, detail="Not found")

    active_series = await get_current_series_slug(session)
    if not active_series:
        raise HTTPException(status_code=400, detail="No active event series configured")

    base_slug = slugify(event_data.name)[:40]
    slug = f"{base_slug}-{token_urlsafe(4)}"

    event = Event(
        name=event_data.name,
        slug=slug,
        description=event_data.description,
        owner_id=user.id,
        phase=EventPhase.VOTING,  # test events start in voting phase for e2e tests
        voting_open=True,
        demo_links_optional=True,
        feature_flags_csv=active_series,
        # Disable validation for test events — avoids external API calls (GitHub, itch)
        # that add latency and burn rate limits during e2e test runs.
        repo_validation="none",
        demo_validation="none",
    )

    session.add(event)
    await session.commit()
    await session.refresh(event)

    # Reload with projects relationship for max_votes_per_user computation
    stmt = (
        select(Event).where(Event.id == event.id).options(selectinload(Event.projects))
    )
    event = await scalar_one_or_none(session, stmt)

    return EventPublic.model_validate(event)


@router.post("/test/cleanup")
async def cleanup_test_data(
    session: Annotated[AsyncSession, Depends(get_session)],
):
    """Delete all test data created by e2e tests. Only available when enable_test_endpoints is true.

    Unauthenticated on purpose: the e2e teardown has no way to mint an admin, and
    production refuses to boot with enable_test_endpoints set, so this route only
    ever exists in dev and CI."""
    if not getattr(settings, "enable_test_endpoints", False):
        raise HTTPException(status_code=404, detail="Not found")

    from sqlalchemy import text

    emails = """
        email LIKE 'test+pw%@example.com'
        OR email LIKE 'organizer+%@test.local'
        OR email LIKE 'attendee+%@test.local'
        OR email LIKE 'admin+%@test.local'
        OR email LIKE 'judge-%@judge.invalid'
    """
    users = f"SELECT id FROM users WHERE {emails}"
    projects = f"SELECT id FROM projects WHERE owner_id IN ({users})"
    events = f"SELECT id FROM events WHERE owner_id IN ({users})"

    # Ordered so every referencing row is gone before its target.
    for statement in (
        f"DELETE FROM vote_audit_logs WHERE voter_id IN ({users}) OR actor_id IN ({users}) OR project_id IN ({projects})",
        f"DELETE FROM votes WHERE voter_id IN ({users}) OR project_id IN ({projects})",
        f"DELETE FROM judge_scores WHERE judge_id IN ({users}) OR project_id IN ({projects}) OR event_id IN ({events})",
        f"DELETE FROM judge_codes WHERE event_id IN ({events})",
        f"DELETE FROM event_judges WHERE user_id IN ({users}) OR event_id IN ({events})",
        f"DELETE FROM project_collaborators WHERE user_id IN ({users}) OR project_id IN ({projects})",
        f"DELETE FROM projects WHERE owner_id IN ({users})",
        f"DELETE FROM event_attendees WHERE user_id IN ({users}) OR event_id IN ({events})",
        f"DELETE FROM events WHERE owner_id IN ({users})",
        f"DELETE FROM referrals WHERE user_id IN ({users})",
        f"DELETE FROM users WHERE {emails}",
    ):
        await session.execute(text(statement))

    await session.commit()
    return {"message": "Test data cleaned up"}
