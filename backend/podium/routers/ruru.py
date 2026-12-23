"""Teams and repos for Ruru, the AI code share checker.

Machine to machine, so it has its own token (PODIUM_RURU_TOKEN) instead of a
user login. The path and shape match what Ruru's Nest source already reads, so
Ruru only needs a base URL and a token.

Deliberately small: no member names, emails or join codes. Ruru does not need
them, and teens' details should not travel further than they have to.
"""

from datetime import datetime, timezone
from hmac import compare_digest
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel
from sqlalchemy.orm import selectinload
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from podium.config import settings
from podium.db.postgres import Event, get_ro_session, scalar_one_or_none

router = APIRouter(prefix="/api/v1/events", tags=["ruru"])


class RuruProject(BaseModel):
    id: str
    name: str
    repo_url: str | None


class RuruProjects(BaseModel):
    projects: list[RuruProject]
    synced_at: datetime


def require_ruru_token(request: Request) -> None:
    """404 when no token is configured, so the route does not exist until it is wanted."""
    expected = str(settings.get("ruru_token", "") or "")
    if not expected:
        raise HTTPException(status_code=404, detail="Not found")
    header = request.headers.get("authorization", "")
    scheme, _, supplied = header.partition(" ")
    if scheme.lower() != "bearer" or not compare_digest(
        supplied.encode(), expected.encode()
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        )


@router.get(
    "/{event_id_or_slug}/projects",
    operation_id="getRuruProjects",
    dependencies=[Depends(require_ruru_token)],
)
async def get_teams_and_repos(
    event_id_or_slug: Annotated[str, Path(title="Event ID or slug")],
    session: Annotated[AsyncSession, Depends(get_ro_session)],
) -> RuruProjects:
    """Every team in an event, drafts included, with the repo they have linked."""
    try:
        match = Event.id == UUID(event_id_or_slug)
    except ValueError:
        match = Event.slug == event_id_or_slug
    event = await scalar_one_or_none(
        session, select(Event).where(match).options(selectinload(Event.projects))
    )
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")
    return RuruProjects(
        projects=[
            RuruProject(
                id=str(p.id),
                name=p.team_name or p.name,
                repo_url=p.repo or None,
            )
            for p in sorted(event.projects, key=lambda p: (p.team_name or p.name).casefold())
        ],
        synced_at=datetime.now(timezone.utc),
    )
