"""
A trip as its page and its card show it, and the time zones you are in from one to the next (features §7b, §19b).

`your_zones` is `YourClock` told to the app: it draws each day of the week in the zone you will be in.
"""

from collections.abc import Iterable, Sequence
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.trip import TripBeside, TripFacts, TripPart, WaitingTask
from jess.commands.items.common import OPEN_STATUSES
from jess.commands.scheduling.spans import Span, days_of
from jess.commands.trips.cards import FoundTrip
from jess.commands.trips.commands import TripView, get_trip, list_trips
from jess.commands.trips.travels import Part, PartOfTrip
from jess.commands.trips.waiting import named
from jess.commands.zones import NoTimeZoneError, YourClock, current_zone, home_zone
from jess.db.item_models import Item
from jess.db.trip_models import TripEvent, TripItem

_MOMENT = timedelta(microseconds=1)


class TripWait(WaitingTask):
    # False: you said you can do it there
    waits: bool


class TripShown(TripFacts):
    id: UUID
    # You keep home's time there
    home_time: bool
    project_id: UUID


class TripPage(TripShown):
    # The tasks that wait until you are home, and those you said don't
    waits: list[TripWait]


class ZoneFrom(BaseModel):
    """The time zone you are in from a moment on, until the next."""

    starts_at: datetime
    time_zone: str


class TripsShown(BaseModel):
    # Where you are before the first of `zones`. None: you never said, and no device did
    home_zone: str | None
    zones: list[ZoneFrom]
    trips: list[TripShown]


async def read_trips_shown(session: AsyncSession) -> TripsShown:
    home = await _home(session)
    parts: dict[UUID, list[PartOfTrip]] = {}
    for row in (await session.execute(select(TripEvent).order_by(TripEvent.starts_at, TripEvent.id))).scalars():
        parts.setdefault(row.trip_id, []).append(PartOfTrip.kept(row))
    trips = [await _shown(session, each, parts.get(each.id, []), home) for each in await list_trips(session)]
    return TripsShown(home_zone=home and home.key, zones=await _your_zones(session), trips=trips)


async def _home(session: AsyncSession) -> ZoneInfo | None:
    try:
        return await home_zone(session)
    except NoTimeZoneError:
        return None


async def _your_zones(session: AsyncSession) -> list[ZoneFrom]:
    try:
        zone = await current_zone(session)
    except NoTimeZoneError:
        return []
    return [ZoneFrom(starts_at=at, time_zone=key) for at, key in zone.turns()] if isinstance(zone, YourClock) else []


async def read_trip_page(session: AsyncSession, trip_id: UUID) -> TripPage:
    trip = await get_trip(session, trip_id)
    query = select(TripEvent).where(TripEvent.trip_id == trip.id).order_by(TripEvent.starts_at, TripEvent.id)
    parts = [PartOfTrip.kept(row) for row in (await session.execute(query)).scalars()]
    shown = await _shown(session, trip, parts, await _home(session))
    return TripPage(**shown.model_dump(), waits=await _waits(session, trip.id))


async def _shown(
    session: AsyncSession, trip: TripView, parts: Sequence[PartOfTrip], home: ZoneInfo | None
) -> TripShown:
    of_it = {"id": trip.id, "home_time": trip.home_time, "project_id": trip.project_id}
    project = (await session.get_one(Item, trip.project_id)).title
    return TripShown(**of_it, **_facts(trip, parts, home, project, bike=trip.bike).model_dump())


def _facts(
    trip: TripView | FoundTrip, parts: Iterable[PartOfTrip], home: ZoneInfo | None, project: str | None, *, bike: bool
) -> TripFacts:
    return TripFacts(
        place=trip.place,
        time_zone=trip.time_zone,
        home_zone=home and home.key,
        starts_at=trip.starts_at,
        ends_at=trip.ends_at,
        base_address=trip.base_address,
        bike=bike,
        project=project,
        events=[
            TripPart(event_id=each.event_id, part=each.part.value, starts_at=each.starts_at, ends_at=each.ends_at)
            for each in parts
        ],
        travel_days=_travel_days(trip, parts, home) if home else [],
    )


def _travel_days(trip: TripView | FoundTrip, parts: Iterable[PartOfTrip], home: ZoneInfo) -> list[date]:
    """As the plan has them: the days it begins and ends, and those of the way there and back."""
    ends = [] if trip.ends_at is None else [trip.ends_at - _MOMENT]
    found = {at.astimezone(home).date() for at in (trip.starts_at, *ends)}
    for each in parts:
        if each.part is not Part.STAYS:
            found.update(days_of(Span(each.starts_at, each.ends_at - _MOMENT), home))
    return sorted(found)


async def found_beside(session: AsyncSession, found: FoundTrip) -> TripBeside:
    """The trip a card asks about, as it would be."""
    project = None
    if found.project_id is not None and (item := await session.get(Item, found.project_id)) is not None:
        project = item.title
    facts = _facts(found, found.events, await _home(session), project, bike=False)
    return TripBeside(**facts.model_dump())


async def _waits(session: AsyncSession, trip_id: UUID) -> list[TripWait]:
    query = select(Item, TripItem.waits).join(TripItem, TripItem.item_id == Item.id)
    query = query.where(TripItem.trip_id == trip_id, TripItem.waits | TripItem.yours, Item.status.in_(OPEN_STATUSES))
    rows = (await session.execute(query.order_by(Item.due.nulls_last(), Item.id))).all()
    waits = {item.id: waits for item, waits in rows}
    tasks = await named(session, [item for item, _ in rows])
    return [TripWait(**each.model_dump(), waits=waits[each.item_id]) for each in tasks]
