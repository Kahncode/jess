"""
Getting around, as a plan counts it (features §7, tech §3.7).

The trips of what stays where it is, your appointments and the blocks no plan moves, are taken time. A task still to be
placed brings its way there and back from home, asked about for the middle of a day, as nobody knows yet when it will
be. One near where you stay on a trip has it from there, and is done on the trip if it can. Tasks near each other may share a trip. The trips themselves are worked out for real once the plan is written.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import combinations
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.planning.rules import as_spans
from jess.commands.scheduling import spans
from jess.commands.secrets.client import SecretsClient
from jess.commands.travel.between import Around, Between, Key, Way, betweens_of
from jess.commands.travel.choosing import kilometers
from jess.commands.travel.rows import TripRow, read_rows
from jess.commands.travel.rules import TravelMode
from jess.commands.travel.situation import read_around
from jess.commands.travel.stays import OnTrip, Stay, Stays
from jess.commands.travel.stops import PlaceOf, Stop, places_of, read_stops
from jess.commands.travel.times import PASSING, Trip, Unknown
from jess.commands.travel.working_out import SAME_KM, Ways, work_out
from jess.commands.travel.writing import KNOWN, ways_of
from jess.commands.zones import current_zone
from jess.providers.places import Position
from jess.providers.routes import Moment
from jess.solver.types import Busy, Near, Task, Week

# So near, you go straight from one task to the other
_NEAR_KM = 2
_MINUTE = timedelta(minutes=1)


@dataclass(frozen=True)
class Places:
    """Where everything of a plan is, as the database has it."""

    around: Around
    # What stays where it is
    stops: tuple[Stop, ...]
    tasks: dict[UUID, PlaceOf]
    # The modes you asked for, for a trip of what stays, and for those of a task's blocks
    asked: dict[Key, TravelMode]
    asked_for_tasks: dict[tuple[UUID, Way], TravelMode]
    # What was worked out already, which may be written again while the plan is made
    rows: dict[Key, TripRow] = field(compare=False)
    # Those you are on in these weeks
    away: tuple[OnTrip, ...] = ()


async def read_places(session: AsyncSession, week: Week, movable: Mapping[UUID, UUID]) -> Places:
    """`movable`: the item of each block the plan may move."""
    every = await read_stops(session, week.period.starts_at, week.period.ends_at)
    stops = tuple(each for each in every if each.anchor.block_id not in movable)
    rows = await read_rows(session, week.period.starts_at, [each.anchor for each in every])
    asked = {key: row.asked_mode for key, row in rows.items() if row.asked_mode}
    of_tasks = {
        (movable[anchor.block_id], way): mode
        for (anchor, way), mode in sorted(asked.items(), key=str)
        if anchor.block_id is not None and anchor.block_id in movable
    }
    tasks = await places_of(session, [each.id for each in week.tasks])
    away = (await Stays.read(session)).during(week.now, week.period.ends_at)
    return Places(await read_around(session), stops, tasks, asked, of_tasks, rows, away)


async def with_travel(session: AsyncSession, client: SecretsClient, week: Week, places: Places) -> Week:
    ways = ways_of(session, client, KNOWN, places.around.home, week.now)
    trips = await _trips(session, ways, week, places)
    noon = (week.now.astimezone(await current_zone(session)) + timedelta(days=1)).replace(
        hour=12, minute=0, second=0, microsecond=0
    )
    located = await _located(ways, places.tasks)
    on = {each: trip for each, at in located.items() if (trip := await _trip_near(ways, at, places.away))}
    tasks = []
    for each in week.tasks:
        if (trip := on.get(each.id)) is not None:
            tasks.append(await _with_way(ways.on(trip.stay), _during(each, trip), located[each.id], places, noon))
        else:
            tasks.append(await _with_way(ways, each, located.get(each.id), places, noon))
    going = {each.id for each in tasks if each.travel_there or each.travel_back}
    near = tuple[Near, ...]()
    for stay in {None, *(trip.stay for trip in on.values())}:
        here = {each: at for each, at in located.items() if each in going and _stay(on.get(each)) == stay}
        near += await _near(ways.on(stay), here, noon)
    return week.model_copy(update={"tasks": tuple(tasks), "busy": (*week.busy, *trips), "near": near})


async def _trips(session: AsyncSession, ways: Ways, week: Week, places: Places) -> list[Busy]:
    """Taken time, but for what a pinned block or an appointment takes itself."""
    taken = [spans.Span(each.starts_at, each.ends_at) for each in (*week.pinned, *places.stops)]
    found = []
    for between in betweens_of(places.stops, await current_zone(session)):
        if between.is_over(week.now):
            continue
        for starts_at, ends_at in await _times(ways, between, places):
            free = spans.without((spans.Span(starts_at, ends_at),), spans.merged(taken))
            found += [Busy(starts_at=each.starts_at, ends_at=each.ends_at, is_meeting=False) for each in free]
    return found


async def _times(ways: Ways, between: Between, places: Places) -> list[tuple[datetime, datetime]]:
    """Without those you moved or deleted yourself: your calendar says when they are."""
    digest = places.around.digest(between, places.asked)
    rows = {key: places.rows.get(key) for key in between.keys}
    yours = {key for key, row in rows.items() if row is not None and row.yours}
    written = [row for key, row in rows.items() if row is not None and key not in yours]
    if len(written) + len(yours) == len(rows) and all(_holds(row, digest) for row in written):
        return [(row.starts_at, row.ends_at) for row in written if row.starts_at and row.ends_at]
    legs = await work_out(ways, between, places.asked)
    return [
        (leg.starts_at, leg.ends_at) for key, leg in legs.items() if key not in yours and leg.starts_at and leg.ends_at
    ]


def _holds(row: TripRow, digest: str) -> bool:
    return row.made_from == digest and row.why not in PASSING


async def _located(ways: Ways, places: Mapping[UUID, PlaceOf]) -> dict[UUID, Position]:
    found = {each: await ways.position(place) for each, place in places.items()}
    return {each: at for each, at in found.items() if isinstance(at, Position)}


def _stay(trip: OnTrip | None) -> Stay | None:
    return trip.stay if trip else None


async def _trip_near(ways: Ways, there: Position, away: Sequence[OnTrip]) -> OnTrip | None:
    """The first trip you stay nearer to it on than home is."""
    if isinstance(home := await ways.at_home(), Unknown):
        return None
    for trip in away:
        base = await ways.on(trip.stay).at_start()
        if isinstance(base, Position) and kilometers(base, there) < kilometers(home, there):
            return trip
    return None


def _during(task: Task, trip: OnTrip) -> Task:
    """On the trip, when it has the room."""
    here = spans.Span(
        trip.starts_at, trip.ends_at or max((each.ends_at for each in task.allowed), default=trip.starts_at)
    )
    allowed = tuple(spans.Span(each.starts_at, each.ends_at) for each in task.allowed)
    there = spans.meeting(allowed, (here,))
    room = sum((each.ends_at - each.starts_at for each in there), timedelta())
    return task.model_copy(update={"allowed": as_spans(there)}) if room >= (task.minutes or 0) * _MINUTE else task


async def _with_way(ways: Ways, task: Task, there: Position | None, places: Places, noon: datetime) -> Task:
    home = await ways.at_start()
    if there is None or isinstance(home, Unknown) or kilometers(home, there) <= SAME_KM:
        return task
    asked = places.asked_for_tasks
    going = await _minutes(ways, Trip(home, there, Moment(noon, arriving=True)), asked.get((task.id, Way.THERE)))
    back = await _minutes(ways, Trip(there, home, Moment(noon)), asked.get((task.id, Way.BACK)))
    return task.model_copy(update={"travel_there": going or 0, "travel_back": back or 0})


async def _minutes(ways: Ways, trip: Trip, asked: TravelMode | None = None) -> int | None:
    found = await ways.choose(trip, asked)
    return None if isinstance(found, Unknown) else -(-found.time.total // _MINUTE)


async def _near(ways: Ways, located: Mapping[UUID, Position], noon: datetime) -> tuple[Near, ...]:
    found = []
    for one, other in combinations(sorted(located), 2):
        ends = located[one], located[other]
        distance = kilometers(*ends)
        if distance > _NEAR_KM:
            continue
        minutes = 0 if distance <= SAME_KM else await _minutes(ways, Trip(*ends, Moment(noon)))
        if minutes is not None:
            found.append(Near(one=one, other=other, minutes=minutes))
    return tuple(found)
