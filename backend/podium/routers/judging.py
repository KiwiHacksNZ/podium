"""
Judging endpoints.

Judges score every project in an event 1-10 on four criteria while the event's
judging round is open. Organizers then lock in the top FINALIST_COUNT projects by
mean judge score; those finalists are what attendees rank.

Judging access is per event: an organizer either adds a judge directly or hands
out the event's 6-digit judge code, which the judge redeems here.
"""

from hashlib import sha256
from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from pydantic import BaseModel
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession
from sqlalchemy.orm import selectinload

from podium.authz import get_judged_event
from podium.config import settings
from podium.constants import BAD_ACCESS, JudgingCriterion
from podium.cache import cache_get, cache_incr
from podium.stations import route_order, start_late_judge
from podium.db.postgres import (
    Event,
    EventJudgeLink,
    JudgeCode,
    JudgeScore,
    JudgeScorePublic,
    JudgeScoreUpsert,
    Project,
    User,
    get_session,
    scalar_all,
    scalar_one_or_none,
)
from podium.routers.events import request_ip
from podium.routers.auth import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    _set_access_cookie,
    create_access_token,
    get_current_user,
)

router = APIRouter(prefix="/judging", tags=["judging"])

# Judge codes are only 6 digits, so redemption needs guessing protection — but a
# plain per-IP request limit would count a room of judges typing *correct* codes
# off printed cards, all behind the venue's one NAT address, and lock them out.
# Only failures are counted, so a judge who gets their code right is never
# throttled, while an attacker gets 20 guesses an hour against a 1,000,000 space.
JUDGE_REDEEM_MAX_FAILURES = 20
JUDGE_REDEEM_FAILURE_WINDOW = 3600


async def _count_redeem_failure(fail_key: str) -> None:
    await cache_incr(fail_key, ttl=JUDGE_REDEEM_FAILURE_WINDOW)


class JudgeProject(BaseModel):
    """A project as the judge sees it, with their own score if already given."""

    id: UUID
    name: str
    team_name: str
    repo: str
    demo: str
    description: str
    image_url: str
    owner_display_name: str
    # Owner first, then collaborators
    member_names: list[str]
    ai_declaration: str
    ai_under_limit: bool | None
    # Expo table number, when the event is using stations
    station: int | None = None
    my_score: JudgeScorePublic | None = None


class JudgeProjects(BaseModel):
    projects: list[JudgeProject]


class RedeemJudgeCode(BaseModel):
    code: str
    name: str
    email: str


class JudgeCodeRedeemed(BaseModel):
    access_token: str
    token_type: str
    event_id: UUID
    event_name: str
    event_slug: str


class JudgeResult(BaseModel):
    """Aggregate judge standing for one project."""

    project_id: UUID
    name: str
    team_name: str
    member_names: list[str]
    ai_under_limit: bool | None
    judge_score: float
    judge_count: int
    is_finalist: bool
    averages: dict[str, float]


def _member_names(project: Project) -> list[str]:
    """Display names of the owner then collaborators, skipping blanks."""
    names = [project.owner_display_name, *project.collaborator_display_names]
    return [n for n in names if n]


def _score_to_public(score: JudgeScore) -> JudgeScorePublic:
    return JudgeScorePublic(
        project_id=score.project_id,
        originality=score.originality,
        technicality=score.technicality,
        theme=score.theme,
        usability=score.usability,
        total=score.total,
        updated_at=score.updated_at,
    )


@router.post("/redeem")
async def redeem_judge_code(
    request: Request,
    body: RedeemJudgeCode,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> JudgeCodeRedeemed:
    """Claim judge access with the 6-digit code, a name and an email — no sign-in.

    Accepts either a printed card's single-use code, which is burned here, or the
    event's shared judge_code, which is not. Provisions a lightweight, code-only
    judge account keyed by (event, email), so a judge given a replacement card
    still lands on their existing scores. The email is kept against the event so
    organisers can contact their judges.
    """
    ip = request_ip(request)
    fail_key = f"judge-redeem-fail:{ip}"
    if (await cache_get(fail_key) or 0) >= JUDGE_REDEEM_MAX_FAILURES:
        raise HTTPException(
            status_code=429,
            detail="Too many invalid judge codes from this network — ask an organiser for help",
        )

    code = body.code.strip()
    if not (len(code) == 6 and code.isdigit()):
        await _count_redeem_failure(fail_key)
        raise HTTPException(status_code=400, detail="Judge codes are 6 digits")

    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Enter your name")

    contact_email = body.email.strip().lower()
    if "@" not in contact_email or "." not in contact_email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Enter a valid email address")

    # Printed cards carry single-use codes; the event's own judge_code is the
    # shared fallback for anyone handing codes out ad hoc.
    card = await scalar_one_or_none(
        session, select(JudgeCode).where(JudgeCode.code == code)
    )
    if card is not None and card.redeemed_at is not None:
        await _count_redeem_failure(fail_key)
        raise HTTPException(
            status_code=409,
            detail="That card has already been used — ask an organiser for another",
        )

    if card is not None:
        lookup = select(Event).where(Event.id == card.event_id)
    else:
        lookup = select(Event).where(Event.judge_code == code)
    event = await scalar_one_or_none(session, lookup)
    if not event or event.deleted_at is not None:
        await _count_redeem_failure(fail_key)
        raise HTTPException(status_code=404, detail="That judge code isn't valid")

    # Deterministic placeholder identity: the same email redeeming the same
    # event resumes prior scoring. Deliberately NOT keyed on the address itself
    # — a judge code must never mint a session for someone's real account, so
    # the login identity stays inside the unroutable @judge.invalid namespace
    # and the address they gave is kept on the link row instead.
    digest = sha256(f"{contact_email}:{event.id}".encode()).hexdigest()[:32]
    email = f"judge-{digest}@judge.invalid"

    judge = await scalar_one_or_none(
        session, select(User).where(User.email == email)
    )
    if judge is None:
        judge = User(email=email, first_name=name[:50], display_name=name[:255])
        session.add(judge)
        await session.commit()
        await session.refresh(judge)

    already = await scalar_one_or_none(
        session,
        select(EventJudgeLink).where(
            EventJudgeLink.event_id == event.id, EventJudgeLink.user_id == judge.id
        ),
    )
    if already:
        already.judge_email = contact_email
    else:
        link = EventJudgeLink(
            event_id=event.id, user_id=judge.id, judge_email=contact_email
        )
        await start_late_judge(session, link)
        session.add(link)

    if card is not None:
        card.redeemed_at = datetime.now(timezone.utc)
        card.redeemed_by_id = judge.id
    await session.commit()

    token = create_access_token(
        data={"sub": email},
        expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
        token_type="access",
    )
    _set_access_cookie(response, token)
    return JudgeCodeRedeemed(
        access_token=token,
        token_type="access",
        event_id=event.id,
        event_name=event.name,
        event_slug=event.slug,
    )


@router.get("/{event_id}/projects")
async def list_projects_to_judge(
    event_id: Annotated[UUID, Path(title="Event ID")],
    judge: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> JudgeProjects:
    """Every project in the event, with this judge's existing scores, in the order
    this judge should visit them."""
    event = await get_judged_event(event_id, judge, session)
    if not event.judging_open:
        raise HTTPException(
            status_code=403, detail="Judging is not open for this event"
        )

    projects = await scalar_all(
        session,
        select(Project)
        .where(Project.event_id == event_id, Project.is_draft.is_(False))
        .options(selectinload(Project.owner), selectinload(Project.collaborators))
        # Judges find projects by team, so group named teams first, A-Z
        .order_by(Project.team_name == "", Project.team_name, Project.name),
    )
    # At an expo, walk the stations from this judge's own start instead
    if stations := [p.station for p in projects if p.station is not None]:
        link = await scalar_one_or_none(
            session,
            select(EventJudgeLink).where(
                EventJudgeLink.event_id == event_id, EventJudgeLink.user_id == judge.id
            ),
        )
        route = route_order(
            stations,
            link.start_station if link else None,
            link.route_reverse if link else False,
        )
        visit = {station: i for i, station in enumerate(route)}
        projects = sorted(projects, key=lambda p: visit.get(p.station, len(visit)))

    my_scores = {
        s.project_id: s
        for s in await scalar_all(
            session,
            select(JudgeScore).where(
                JudgeScore.event_id == event_id, JudgeScore.judge_id == judge.id
            ),
        )
    }

    return JudgeProjects(
        projects=[
            JudgeProject(
                id=p.id,
                name=p.name,
                team_name=p.team_name,
                repo=p.repo,
                demo=p.demo,
                description=p.description,
                image_url=p.image_url,
                owner_display_name=p.owner_display_name,
                member_names=_member_names(p),
                ai_declaration=p.ai_declaration,
                ai_under_limit=p.ai_under_limit,
                station=p.station,
                my_score=(
                    _score_to_public(my_scores[p.id]) if p.id in my_scores else None
                ),
            )
            for p in projects
        ]
    )


@router.put("/{event_id}/scores/{project_id}")
async def score_project(
    event_id: Annotated[UUID, Path(title="Event ID")],
    project_id: Annotated[UUID, Path(title="Project ID")],
    scores: JudgeScoreUpsert,
    judge: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> JudgeScorePublic:
    """Create or replace this judge's score for one project."""
    event = await get_judged_event(event_id, judge, session)
    if not event.judging_open:
        raise HTTPException(
            status_code=403, detail="Judging is not open for this event"
        )

    project = await scalar_one_or_none(
        session,
        select(Project)
        .where(Project.id == project_id)
        .with_for_update(read=True)  # Serialize eligibility checks with team edits
        .options(selectinload(Project.collaborators)),
    )
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    if project.event_id != event_id or project.is_draft:
        raise HTTPException(status_code=400, detail="Project is not in the event")
    if judge.id == project.owner_id or judge in project.collaborators:
        raise HTTPException(
            status_code=403, detail="Judges cannot score their own project"
        )

    existing = await scalar_one_or_none(
        session,
        select(JudgeScore).where(
            JudgeScore.judge_id == judge.id, JudgeScore.project_id == project_id
        ),
    )
    if existing:
        for criterion in JudgingCriterion:
            setattr(existing, criterion.value, getattr(scores, criterion.value))
        existing.updated_at = datetime.now(timezone.utc)
        score = existing
    else:
        score = JudgeScore.model_validate(
            scores,
            update={
                "judge_id": judge.id,
                "project_id": project_id,
                "event_id": event_id,
            },
        )
        session.add(score)

    await session.commit()
    await session.refresh(score)
    return _score_to_public(score)


@router.get("/{event_id}/results")
async def judging_results(
    event_id: Annotated[UUID, Path(title="Event ID")],
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[JudgeResult]:
    """Aggregate judge standings, best first. This event's judges, its owner, and
    superadmins can see this."""
    stmt = (
        select(Event)
        .where(Event.id == event_id)
        .options(selectinload(Event.judges))
    )
    event = await scalar_one_or_none(session, stmt)
    if not event or event.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Event not found")
    is_organizer = event.owner_id == user.id or user.is_superadmin
    if not is_organizer and user.id not in {j.id for j in event.judges}:
        raise BAD_ACCESS

    projects = await scalar_all(
        session,
        select(Project)
        .where(Project.event_id == event_id, Project.is_draft.is_(False))
        .options(
            selectinload(Project.judge_scores),
            selectinload(Project.owner),
            selectinload(Project.collaborators),
        ),
    )

    results = [
        JudgeResult(
            project_id=p.id,
            name=p.name,
            team_name=p.team_name,
            member_names=_member_names(p),
            ai_under_limit=p.ai_under_limit,
            judge_score=p.judge_score,
            judge_count=p.judge_count,
            is_finalist=p.is_finalist,
            averages={
                criterion.value: (
                    round(
                        sum(getattr(s, criterion.value) for s in p.judge_scores)
                        / len(p.judge_scores),
                        2,
                    )
                    if p.judge_scores
                    else 0.0
                )
                for criterion in JudgingCriterion
            },
        )
        for p in projects
    ]
    results.sort(key=lambda r: (r.judge_score, r.judge_count), reverse=True)
    return results


# =============================================================================
# TEST-ONLY ENDPOINT
# =============================================================================


@router.post("/test/{event_id}/grant-judge")
async def grant_self_judge(
    event_id: Annotated[UUID, Path(title="Event ID")],
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, bool]:
    """Make the calling user a judge for this event, so e2e tests don't need the
    code-redemption dance. Only available when enable_test_endpoints is true."""
    if not getattr(settings, "enable_test_endpoints", False):
        raise HTTPException(status_code=404, detail="Not found")

    event = await session.get(Event, event_id)
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")

    already = await scalar_one_or_none(
        session,
        select(EventJudgeLink).where(
            EventJudgeLink.event_id == event_id, EventJudgeLink.user_id == user.id
        ),
    )
    if not already:
        link = EventJudgeLink(event_id=event_id, user_id=user.id)
        await start_late_judge(session, link)
        session.add(link)
        await session.commit()
    return {"granted": True}
