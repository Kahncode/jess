"""
What you have to go to (features §7): the events you accepted, and the planned tasks, that have a place.

Read from the copy of the calendars and the blocks. An event Jess wrote is never one: neither travel nor a task's block.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.jess_calendar import jess_calendar
from jess.commands.calendars.writes import WritableCalendar
from jess.commands.places.views import PlaceSource
from jess.commands.travel.physical import physical_place
from jess.commands.travel.stays import Stay, Stays
from jess.db.calendar_models import CalendarEventRow
from jess.db.connection_models import CalendarRow, Connection
from jess.db.item_models import Item
from jess.db.place_models import Place
from jess.db.planning_models import PlannedBlock
from jess.providers.calendars import Role
from jess.providers.events import EventKind, Reply
from shared.sign_in_contract import Permission


@dataclass(frozen=True)
class Anchor:
    """What a trip is for: an event, by the provider's ids, or a planned block."""

    calendar_id: str | None = None
    event_id: str | None = None
    block_id: UUID | None = None


@dataclass(frozen=True)
class PlaceOf:
    """
    Where something happens.

    `address` alone for all but a place from Google Maps, whose ID there says which it is: its words are only yours.
    """

    address: str
    # Of `places`, and at Google Maps
    place_id: UUID | None = None
    ref: str | None = None

    def is_same(self, other: PlaceOf) -> bool:
        """By what is known without asking: False says nothing."""
        if self.ref is not None or other.ref is not None:
            return self.ref == other.ref
        return self.address.casefold() == other.address.casefold()


@dataclass(frozen=True)
class Stop:
    anchor: Anchor
    starts_at: datetime
    ends_at: datetime
    place: PlaceOf
    # The main calendar its travel goes in. None: you didn't allow it, or there is none
    goes_in: WritableCalendar | None
    # Where you stay then, on a trip. None: you are at home
    stay: Stay | None = None
    # You leave by it, as by a flight: nothing takes you back from there
    one_way: bool = False


async def read_stops(session: AsyncSession, starts_at: datetime, ends_at: datetime) -> list[Stop]:
    """All that is in the period, the earliest first: what began before it and still goes on has a way back in it."""
    mains, stays = await _Mains.read(session), await Stays.read(session)
    found = [
        *await _events(session, mains, stays, starts_at, ends_at),
        *await _blocks(session, mains, stays, starts_at, ends_at),
    ]
    return sorted(found, key=lambda each: (each.starts_at, each.ends_at, str(each.anchor)))


async def places_of(session: AsyncSession, item_ids: Iterable[UUID]) -> dict[UUID, PlaceOf]:
    query = select(Item.id, Place).join(Place, Place.id == Item.place_id).where(Item.id.in_(item_ids))
    return {row.id: _place_of(row.Place) for row in await session.execute(query.order_by(Item.id))}


def _place_of(place: Place) -> PlaceOf:
    if place.source != PlaceSource.GOOGLE:
        return PlaceOf(place.address)
    return PlaceOf(place.address, place.id, place.source_ref)


@dataclass(frozen=True)
class _Mains:
    """The main calendars Jess may write travel in."""

    by_connection: dict[UUID, WritableCalendar]
    # The oldest account of each space
    by_space: dict[UUID, UUID]
    # The account with the Jess calendar, for a space without one
    otherwise: UUID | None

    @classmethod
    async def read(cls, session: AsyncSession) -> _Mains:
        query = (
            select(Connection, CalendarRow.external_id)
            .join(CalendarRow, CalendarRow.connection_id == Connection.id)
            .where(CalendarRow.main, Connection.account_id.is_not(None))
            .order_by(Connection.id)
        )
        own, found, spaces, otherwise = await jess_calendar(session), {}, {}, None
        for row, external_id in await session.execute(query.execution_options(populate_existing=True)):
            spaces.setdefault(row.space_id, row.id)
            if own is not None and row.account_id == own.account_id:
                otherwise = row.id
            if row.account_id is not None and Permission.OWN_EVENTS_WRITE in row.granted:
                found[row.id] = WritableCalendar(row.account_id, external_id, main=True)
        return cls(found, spaces, otherwise)

    def of_space(self, space_id: UUID) -> WritableCalendar | None:
        connection_id = self.by_space.get(space_id, self.otherwise)
        return self.by_connection.get(connection_id) if connection_id else None


async def _events(
    session: AsyncSession, mains: _Mains, stays: Stays, starts_at: datetime, ends_at: datetime
) -> list[Stop]:
    """
    Busy events you made or accepted, in a calendar of your own.

    One that Google made from a mail isn't one you accepted. Someone else's calendar, shared with you, says where they
    go. A meeting that is in two of your calendars is one, in the main one.

    Of a trip, where you stay is no place to go to, nor is a flight that follows another: you are there.
    """
    event = CalendarEventRow
    query = (
        select(event, CalendarRow.external_id.label("calendar"), CalendarRow.connection_id)
        .join(CalendarRow, CalendarRow.id == event.calendar_id)
        .where(event.ends_at > starts_at, event.starts_at < ends_at, event.ends_at > event.starts_at)
        .where(event.busy, event.place != "", ~event.made_by_jess, event.kind == EventKind.NORMAL)
        .where(or_(event.reply.is_(None), event.reply == Reply.ACCEPTED), CalendarRow.role == Role.OWNER)
        .order_by(CalendarRow.main.desc(), CalendarRow.connection_id, event.id)
        .execution_options(populate_existing=True)
    )
    found: dict[tuple[str, datetime | None, datetime | None], Stop] = {}
    for row, calendar, connection_id in (await session.execute(query)).all():
        if row.starts_at is None or row.ends_at is None or (address := physical_place(row.place)) is None:
            continue
        leg, stay = stays.events.get(row.id), stays.at(row.starts_at)
        if row.id in stays.events:
            if leg is None or leg.stay is None:
                continue
            stay = leg.stay
        anchor, goes_in = Anchor(calendar_id=calendar, event_id=row.external_id), mains.by_connection.get(connection_id)
        stop = Stop(anchor, row.starts_at, row.ends_at, PlaceOf(address), goes_in, stay, one_way=leg is not None)
        found.setdefault((row.uid or f"{calendar} {row.external_id}", row.starts_at, row.ends_at), stop)
    return list(found.values())


async def _blocks(
    session: AsyncSession, mains: _Mains, stays: Stays, starts_at: datetime, ends_at: datetime
) -> list[Stop]:
    row = PlannedBlock
    query = (
        select(row.id, row.starts_at, row.ends_at, Item.space_id, Place)
        .join(Item, Item.id == row.item_id)
        .join(Place, Place.id == Item.place_id)
        .where(row.ends_at > starts_at, row.starts_at < ends_at)
        .execution_options(populate_existing=True)
    )
    found = []
    for block_id, begins, ends, space_id, place in (await session.execute(query)).all():
        if begins is None or ends is None:
            continue
        goes_in = mains.of_space(space_id)
        found.append(Stop(Anchor(block_id=block_id), begins, ends, _place_of(place), goes_in, stays.at(begins)))
    return found
