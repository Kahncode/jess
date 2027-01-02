"""
A trip and its events in your calendars, looked at after each sync: code alone, with no model.

A flight or a booked stay that moves moves the trip you said yes to, and a card says so. An event someone else invited
you to never does by itself: it asks. When all of them are gone, a card asks whether the trip is off. A card on a trip
you didn't answer yet goes with its events, and what is left of them is read again.
"""

from collections.abc import Sequence
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, execute
from jess.commands.trips.cards import (
    TripTimes,
    changed_card,
    close_found,
    days_words,
    in_title,
    moved_card,
    off_card,
    open_found,
)
from jess.commands.trips.commands import FollowFlights, TripView, list_trips
from jess.commands.trips.travels import Away, PartOfTrip, away
from jess.commands.zones import NoTimeZoneError, home_zone
from jess.db.calendar_models import CalendarEventRow
from jess.db.models import CalendarRow
from jess.db.trip_models import TripEvent, TripLook
from jess.providers.events import EventKind


async def follow_trips(session: AsyncSession, now: datetime) -> None:
    await _close_gone(session)
    trips = [each for each in await list_trips(session) if each.ends_at is None or each.ends_at > now]
    if not trips:
        return
    try:
        home = await home_zone(session)
    except NoTimeZoneError:
        return
    for trip in trips:
        query = select(TripEvent).where(TripEvent.trip_id == trip.id).order_by(TripEvent.starts_at, TripEvent.id)
        parts = [PartOfTrip.kept(each) for each in (await session.execute(query)).scalars()]
        if parts:
            await _follow(session, trip, parts, home, now)


async def _close_gone(session: AsyncSession) -> None:
    gone = []
    for row, trip in await open_found(session):
        ids = {each.event_id for each in trip.events}
        there = await _events(session, trip.events)
        if len(there) < len(ids):
            gone.append(row.id)
            await session.execute(delete(TripLook).where(TripLook.event_id.in_(ids)))
    await close_found(session, gone)


async def _events(session: AsyncSession, parts: Sequence[PartOfTrip]) -> dict[object, CalendarEventRow]:
    query = select(CalendarEventRow).where(CalendarEventRow.id.in_([each.event_id for each in parts]))
    rows = (await session.execute(query.execution_options(populate_existing=True))).scalars()
    return {each.id: each for each in rows if each.reply != "declined"}


async def _follow(
    session: AsyncSession, trip: TripView, parts: Sequence[PartOfTrip], home: ZoneInfo, now: datetime
) -> None:
    there, events = ZoneInfo(trip.time_zone), await _events(session, parts)
    calendars = select(CalendarRow.id).where(CalendarRow.id.in_({each.calendar_id for each in parts}))
    known = set((await session.execute(calendars)).scalars())
    # One of an account you removed, or that is over and left the copy, isn't gone
    stay = [each for each in parts if each.event_id in events or each.calendar_id not in known or each.ends_at <= now]
    if not stay:
        await execute(session, off_card(trip, now), actor=Actor.JESS)
        return
    new = [PartOfTrip.of(events[each.event_id], each.part, there) if each.event_id in events else each for each in stay]
    moved = {each.event_id for each, was in zip(new, stay, strict=True) if each != was}
    if not moved or (times := _times(trip, stay, new)) is None:
        return
    command = FollowFlights(trip_id=trip.id, starts_at=times.starts_at, ends_at=times.ends_at, events=tuple(new))
    if (times.starts_at, times.ends_at) == (trip.starts_at, trip.ends_at):
        await execute(session, command, actor=Actor.JESS)
        return
    days = in_title(trip.place)
    if times.ends_at is not None:
        days = days_words(Away(starts_at=times.starts_at, ends_at=times.ends_at), tuple(new), home, there)
    if any(_is_invitation(events[each]) for each in moved):
        to = TripTimes(trip_id=trip.id, starts_at=times.starts_at, ends_at=times.ends_at, events=tuple(new))
        await execute(session, changed_card(trip, to, days, now), actor=Actor.JESS)
        return
    await execute(session, command, actor=Actor.JESS)
    material = f"{times.starts_at.isoformat()}:{times.ends_at.isoformat() if times.ends_at else ''}"
    await execute(session, moved_card(trip, days, material), actor=Actor.JESS)


def _times(trip: TripView, was: Sequence[PartOfTrip], new: Sequence[PartOfTrip]) -> TripTimes | None:
    """The trip's, with each that was its events' now as they are: one you set yourself stays."""
    before, after = away(was), away(new)
    if before is None or after is None:
        return None
    starts_at = after.starts_at if trip.starts_at == before.starts_at else trip.starts_at
    ends_at = after.ends_at if trip.ends_at == before.ends_at else trip.ends_at
    if ends_at is not None and ends_at <= starts_at:
        return None
    return TripTimes(trip_id=trip.id, starts_at=starts_at, ends_at=ends_at)


def _is_invitation(event: CalendarEventRow) -> bool:
    """Its times are someone else's to change. Google writes those it makes of your own bookings."""
    return event.untrusted and event.kind != EventKind.FROM_MAIL
