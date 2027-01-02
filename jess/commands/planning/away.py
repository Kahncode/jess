"""
What your trips change in a plan (features §7b): the days you travel, and what waits until you are home again.

The days are home's: a trip sets off and comes back there. Those of a trip that is long over aren't asked for.
"""

from collections.abc import Collection, Iterable
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.pace.learning import leave_out
from jess.commands.planning.taken import avoided_times
from jess.commands.planning.tasks import Wanted
from jess.commands.scheduling.spans import Span, days_of, meeting, merged
from jess.commands.series.rules import comes_at
from jess.commands.trips.travels import Part
from jess.commands.zones import home_zone
from jess.db.trip_models import Trip, TripEvent, TripItem

_DAY, _MOMENT = timedelta(days=1), timedelta(microseconds=1)
# Of a trip with no end yet: well after anything that is planned
_LONG = timedelta(days=3650)


async def days_travelling(session: AsyncSession, first: date, last: date) -> tuple[date, ...]:
    """The days you set off and come back, and those with a way there or back, from the first to the last."""
    zone, found = await home_zone(session), set[date]()
    for trip in await session.execute(select(Trip.starts_at, Trip.ends_at)):
        # Whole days end at the midnight after the last
        ends = [] if trip.ends_at is None else [trip.ends_at - _MOMENT]
        found.update(at.astimezone(zone).date() for at in (trip.starts_at, *ends))
    ways = select(TripEvent.starts_at, TripEvent.ends_at).where(TripEvent.part.in_((Part.GOES, Part.RETURNS)))
    for way in await session.execute(ways):
        found.update(days_of(Span(way.starts_at, way.ends_at - _MOMENT), zone))
    return tuple(sorted(each for each in found if first <= each <= last))


@leave_out
async def days_away(session: AsyncSession, first: date, last: date) -> Collection[date]:
    """Every day of every trip: what gets done then says nothing of a usual day."""
    zone, found = await home_zone(session), set[date]()
    period = Span(comes_at(first, None, zone), comes_at(last + _DAY, None, zone))
    for trip in await session.execute(select(Trip.starts_at, Trip.ends_at)):
        for each in meeting((Span(trip.starts_at, trip.ends_at or period.ends_at),), (period,)):
            found.update(days_of(Span(each.starts_at, each.ends_at - _MOMENT), zone))
    return found


class Wait(NamedTuple):
    """An item waits for home from a moment to another."""

    item_id: UUID
    during: Span


async def read_waits(session: AsyncSession) -> list[Wait]:
    """Of every trip, past ones too: a time that passed while you were away was never put off."""
    query = select(TripItem.item_id, Trip.starts_at, Trip.ends_at).join(Trip, Trip.id == TripItem.trip_id)
    rows = (await session.execute(query.where(TripItem.waits).order_by(Trip.starts_at, TripItem.item_id))).all()
    return [Wait(row.item_id, Span(row.starts_at, row.ends_at or row.starts_at + _LONG)) for row in rows]


async def until_home(session: AsyncSession, tasks: Iterable[Wanted], now: datetime) -> dict[UUID, Wanted]:
    """While you are away, what waits comes once you are back. Before that, it is kept off the trip (`kept_off`)."""
    found = {each.id: each for each in tasks}
    for item_id, during in await read_waits(session):
        if (wanted := found.get(item_id)) is not None and during.starts_at <= now < during.ends_at:
            found[item_id] = replace(wanted, from_at=max(wanted.from_at or during.ends_at, during.ends_at))
    return found


async def kept_off(session: AsyncSession, now: datetime) -> dict[UUID, tuple[Span, ...]]:
    """What each item isn't planned in: the times it was moved away from, and the trips it waits out."""
    found = await avoided_times(session, now)
    for item_id, during in await read_waits(session):
        if during.ends_at > now:
            found[item_id] = merged([*found.get(item_id, ()), during])
    return found
