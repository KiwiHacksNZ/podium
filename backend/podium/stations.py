"""
Expo stations: each shipped project gets a numbered table, and each judge walks
every table in order from their own starting point, looping round the room.

A route is just (start station, direction), so judges going round as a group are
simply judges with the same one. The pure functions here decide who starts where;
the two async helpers keep late projects and late judges slotted in.
"""

from collections.abc import Iterable
from typing import TYPE_CHECKING
from uuid import UUID

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from podium.db.postgres.base import scalar_all
from podium.db.postgres.event import Event
from podium.db.postgres.links import EventJudgeLink
from podium.db.postgres.project import Project

if TYPE_CHECKING:
    from collections.abc import Sequence


def route_order(
    stations: Iterable[int], start: int | None, reverse: bool = False
) -> list[int]:
    """Stations in visiting order. If `start` no longer exists, the walk begins at
    the next one along in the direction of travel."""
    ordered = sorted(stations, reverse=reverse)
    if start is None:
        return ordered
    first = next(
        (i for i, s in enumerate(ordered) if (s <= start if reverse else s >= start)),
        0,
    )
    return ordered[first:] + ordered[:first]


def spread_starts(stations: Iterable[int], count: int) -> list[int]:
    """`count` starting stations, spaced as evenly as possible round the loop."""
    ordered = sorted(stations)
    if not ordered:
        return []
    return [ordered[i * len(ordered) // count] for i in range(count)]


def widest_gap_start(stations: Iterable[int], taken: Iterable[int]) -> int | None:
    """The station furthest round the loop from everyone else's start, so a judge
    who turns up late doesn't land on top of one who is already going."""
    ordered = sorted(stations)
    if not ordered:
        return None
    # A start whose table has gone counts as the table that route now begins at
    used = {ordered.index(route_order(ordered, t)[0]) for t in taken}
    if not used:
        return ordered[0]
    size = len(ordered)

    def distance(i: int) -> int:
        return min(min((i - u) % size, (u - i) % size) for u in used)

    return ordered[max(range(size), key=distance)]


def route_units(links: "Sequence[EventJudgeLink]") -> list[list[EventJudgeLink]]:
    """Judges who walk together: one list per group, and one per solo judge."""
    groups: dict[str, list[EventJudgeLink]] = {}
    units: list[list[EventJudgeLink]] = []
    for link in links:
        if link.route_group is None:
            units.append([link])
        elif link.route_group in groups:
            groups[link.route_group].append(link)
        else:
            groups[link.route_group] = [link]
            units.append(groups[link.route_group])
    return units


async def event_stations(session: AsyncSession, event_id: UUID) -> list[int]:
    """Station numbers in use at an event. Empty means it isn't using stations."""
    return await scalar_all(
        session,
        select(Project.station).where(
            Project.event_id == event_id,
            Project.station.is_not(None),
            Project.is_draft.is_(False),
        ),
    )


async def lock_stations(session: AsyncSession, event_id: UUID) -> None:
    """Hold the event row until commit, so two changes can't hand out one number."""
    await session.exec(select(Event.id).where(Event.id == event_id).with_for_update())


async def seat_late_project(session: AsyncSession, project: Project) -> None:
    """Give a project shipped after stations went out the next number along.
    Nobody already standing at a table moves. Does not commit."""
    if project.is_draft or project.station is not None:
        return
    await lock_stations(session, project.event_id)
    stations = await event_stations(session, project.event_id)
    if stations:
        project.station = max(stations) + 1


async def start_late_judge(session: AsyncSession, link: EventJudgeLink) -> None:
    """Give a judge who joins after stations went out a start of their own.
    Does not commit."""
    if link.start_station is not None:
        return
    stations = await event_stations(session, link.event_id)
    if not stations:
        return
    taken = await scalar_all(
        session,
        select(EventJudgeLink.start_station).where(
            EventJudgeLink.event_id == link.event_id,
            EventJudgeLink.start_station.is_not(None),
        ),
    )
    link.start_station = widest_gap_start(stations, taken)
