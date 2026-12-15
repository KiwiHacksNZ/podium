"""
Expo station and judge route endpoints for event owners (and superadmins).

Every change returns the whole overview, so the admin panel never has to work out
what else moved (a swap changes two projects, a group edit several judges).
"""

from enum import Enum
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, Field
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from podium.db.postgres import (
    EventJudgeLink,
    Project,
    User,
    get_session,
    scalar_all,
)
from podium.routers.admin import get_owned_event
from podium.routers.auth import get_current_user
from podium.stations import (
    event_stations,
    lock_stations,
    route_units,
    spread_starts,
)

router = APIRouter(prefix="/events/admin", tags=["events"])

EventId = Annotated[UUID, Path(title="Event ID")]
CurrentUser = Annotated[User, Depends(get_current_user)]
Session = Annotated[AsyncSession, Depends(get_session)]


class StationProject(BaseModel):
    id: UUID
    name: str
    team_name: str
    station: int | None


class JudgeRoute(BaseModel):
    judge_id: UUID
    name: str
    group: str | None
    start_station: int | None
    reverse: bool


class StationsOverview(BaseModel):
    projects: list[StationProject]
    judges: list[JudgeRoute]


class AssignStations(BaseModel):
    # False only numbers projects that don't have a station yet
    renumber: bool = False


class MoveStation(BaseModel):
    station: int = Field(ge=1, le=999)


class RouteLayout(str, Enum):
    """SPREAD - starts spaced evenly round the room, everyone going the same way
    ENDS   - alternate judges start at the first and last station and walk inwards
    """

    SPREAD = "spread"
    ENDS = "ends"


class LayOutRoutes(BaseModel):
    layout: RouteLayout


class JudgeRouteUpdate(BaseModel):
    group: str | None = Field(default=None, pattern=r"^[A-Z]$")
    start_station: int | None = None
    reverse: bool = False


async def _shipped(session: AsyncSession, event_id: UUID) -> list[Project]:
    """Shipped projects in the order stations are first handed out: A-Z by the
    name people know them by, which is how the projector lists them too."""
    projects = await scalar_all(
        session,
        select(Project).where(
            Project.event_id == event_id, Project.is_draft.is_(False)
        ),
    )
    return sorted(
        projects, key=lambda p: ((p.team_name or p.name).lower(), p.name.lower(), p.id)
    )


async def _links(session: AsyncSession, event_id: UUID) -> list[EventJudgeLink]:
    return await scalar_all(
        session,
        select(EventJudgeLink)
        .join(User, User.id == EventJudgeLink.user_id)
        .where(EventJudgeLink.event_id == event_id)
        .order_by(User.display_name, User.id),
    )


async def _overview(session: AsyncSession, event_id: UUID) -> StationsOverview:
    projects = await _shipped(session, event_id)
    projects.sort(key=lambda p: (p.station is None, p.station or 0))
    links = await _links(session, event_id)
    names = {
        u.id: u.display_name or u.first_name
        for u in await scalar_all(
            session, select(User).where(User.id.in_([link.user_id for link in links]))
        )
    }
    return StationsOverview(
        projects=[
            StationProject(id=p.id, name=p.name, team_name=p.team_name, station=p.station)
            for p in projects
        ],
        judges=[
            JudgeRoute(
                judge_id=link.user_id,
                name=names[link.user_id],
                group=link.route_group,
                start_station=link.start_station,
                reverse=link.route_reverse,
            )
            for link in links
        ],
    )


def _lay_out(
    links: list[EventJudgeLink], stations: list[int], layout: RouteLayout
) -> None:
    units = route_units(links)
    starts = spread_starts(stations, len(units))
    for i, unit in enumerate(units):
        from_far_end = layout == RouteLayout.ENDS and i % 2 == 1
        if layout == RouteLayout.ENDS:
            start = max(stations) if from_far_end else min(stations)
        else:
            start = starts[i]
        for link in unit:
            link.start_station = start
            link.route_reverse = from_far_end


@router.get("/{event_id}/stations")
async def get_stations(
    event_id: EventId, user: CurrentUser, session: Session
) -> StationsOverview:
    """Every shipped project's station and every judge's route."""
    await get_owned_event(event_id, user, session)
    return await _overview(session, event_id)


@router.post("/{event_id}/stations")
async def assign_stations(
    event_id: EventId, body: AssignStations, user: CurrentUser, session: Session
) -> StationsOverview:
    """Give every shipped project a station number.

    The first time round, and when renumbering, judges' starting points are spread
    evenly too. Otherwise existing numbers and routes are left alone."""
    await get_owned_event(event_id, user, session)
    await lock_stations(session, event_id)
    projects = await _shipped(session, event_id)
    if not projects:
        raise HTTPException(status_code=400, detail="No submitted projects to number yet")

    fresh = body.renumber or all(p.station is None for p in projects)
    if fresh:
        for number, project in enumerate(projects, start=1):
            project.station = number
        _lay_out(
            await _links(session, event_id),
            [p.station for p in projects],
            RouteLayout.SPREAD,
        )
    else:
        highest = max(p.station or 0 for p in projects)
        for project in projects:
            if project.station is None:
                highest += 1
                project.station = highest

    await session.commit()
    return await _overview(session, event_id)


@router.delete("/{event_id}/stations")
async def clear_stations(
    event_id: EventId, user: CurrentUser, session: Session
) -> StationsOverview:
    """Stop using stations: judges go back to the plain project list. Groups are
    kept in case numbers are handed out again."""
    await get_owned_event(event_id, user, session)
    await lock_stations(session, event_id)
    for project in await _shipped(session, event_id):
        project.station = None
    for link in await _links(session, event_id):
        link.start_station = None
        link.route_reverse = False
    await session.commit()
    return await _overview(session, event_id)


@router.put("/{event_id}/stations/{project_id}")
async def move_project(
    event_id: EventId,
    project_id: Annotated[UUID, Path(title="Project ID")],
    body: MoveStation,
    user: CurrentUser,
    session: Session,
) -> StationsOverview:
    """Move a project to a station, swapping with whoever is already there."""
    await get_owned_event(event_id, user, session)
    await lock_stations(session, event_id)
    projects = await _shipped(session, event_id)
    project = next((p for p in projects if p.id == project_id), None)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found at this event")

    occupant = next(
        (p for p in projects if p.station == body.station and p.id != project_id), None
    )
    if occupant:
        occupant.station = project.station
    project.station = body.station
    await session.commit()
    return await _overview(session, event_id)


@router.post("/{event_id}/judge-routes")
async def lay_out_routes(
    event_id: EventId, body: LayOutRoutes, user: CurrentUser, session: Session
) -> StationsOverview:
    """Set every judge's route at once. A group counts as one."""
    await get_owned_event(event_id, user, session)
    stations = await event_stations(session, event_id)
    if not stations:
        raise HTTPException(status_code=400, detail="Assign stations first")
    _lay_out(await _links(session, event_id), stations, body.layout)
    await session.commit()
    return await _overview(session, event_id)


@router.put("/{event_id}/judge-routes/{judge_id}")
async def update_judge_route(
    event_id: EventId,
    judge_id: Annotated[UUID, Path(title="Judge user ID")],
    body: JudgeRouteUpdate,
    user: CurrentUser,
    session: Session,
) -> StationsOverview:
    """Set one judge's group, start and direction.

    Joining a group takes on its route; changing the route of someone already in a
    group moves the whole group."""
    await get_owned_event(event_id, user, session)
    links = await _links(session, event_id)
    link = next((x for x in links if x.user_id == judge_id), None)
    if link is None:
        raise HTTPException(status_code=404, detail="That judge is not on this event")
    if body.start_station is not None and body.start_station not in await event_stations(
        session, event_id
    ):
        raise HTTPException(status_code=400, detail="No project is at that station")

    group = [
        x
        for x in links
        if body.group is not None and x.route_group == body.group and x is not link
    ]
    joining = link.route_group != body.group
    link.route_group = body.group
    if joining and group:
        link.start_station = group[0].start_station
        link.route_reverse = group[0].route_reverse
    else:
        for member in [link, *group]:
            member.start_station = body.start_station
            member.route_reverse = body.reverse

    await session.commit()
    return await _overview(session, event_id)
