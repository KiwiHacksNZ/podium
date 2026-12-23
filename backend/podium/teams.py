from fastapi import HTTPException
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from podium.db.postgres import (
    Event,
    JudgeScore,
    Project,
    User,
    Vote,
    scalar_one_or_none,
)
from podium.db.postgres.queries import get_current_series_slug


async def attendance_blocker(session: AsyncSession, event: Event) -> str | None:
    """Why nobody can attend this event right now, or None when they can.

    One rule for the "Join this event" button and for joining a team by code.
    """
    active_series = await get_current_series_slug(session)
    if not active_series:
        return "No active event series configured"
    if active_series not in event.feature_flags_list:
        return f"Event is not part of the active series (expected {active_series!r} in {event.feature_flags_list!r})"
    return None


async def add_teammate(
    session: AsyncSession, event: Event, project: Project, member: User
) -> None:
    """Caller locks the project and checks attendance and phase permissions."""
    if member.id == project.owner_id or member in project.collaborators:
        raise HTTPException(
            status_code=400, detail="User is already a collaborator or owner"
        )
    if (
        event.max_team_size is not None
        and 1 + len(project.collaborators) >= event.max_team_size
    ):
        raise HTTPException(
            status_code=400,
            detail=f"This team is full (the limit is {event.max_team_size})",
        )

    vote = await scalar_one_or_none(
        session,
        select(Vote).where(Vote.project_id == project.id, Vote.voter_id == member.id),
    )
    score = await scalar_one_or_none(
        session,
        select(JudgeScore).where(
            JudgeScore.project_id == project.id, JudgeScore.judge_id == member.id
        ),
    )
    if vote or score:
        raise HTTPException(
            status_code=409,
            detail="This person has already voted for or scored this project",
        )
    project.collaborators.append(member)
