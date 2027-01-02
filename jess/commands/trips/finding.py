"""
Finding trips in your calendars (features §7b): code picks the events, and checks what a model read in them.

Only the calendars that are yours: a flight on one shared with you is someone else's. What is picked are flights, trains,
stays and anything else with a place that lasts a night, to come, not declined, that no trip has and that you weren't
asked about before. A model says which belong together, where that is and its days (`look_run`). Code then takes the
times from the events alone, and keeps a trip only when its days are theirs and it has a night away.
"""

import hashlib
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import times_of
from jess.commands.settings import TimeZone
from jess.commands.trips.cards import settled_events
from jess.commands.trips.commands import PlaceName
from jess.commands.trips.travels import Away, Part, PartOfTrip, away, has_a_night
from jess.db.calendar_models import CalendarEventRow
from jess.db.models import CalendarRow, Connection
from jess.db.trip_models import TripEvent, TripLook
from jess.providers.calendars import Role
from jess.providers.events import EventKind

# Read at once: the soonest
MOST_EVENTS = 40
_WORDS_READ = 600
# In the languages a booking comes in
_TRAVEL = re.compile(
    r"\b(flights?|vols?|flug|flüge|vuelos?|volo|voli|v[oô]os?|vlucht|trains?|tgv|eurostar|thalys|ouigo|zug|bahn|"
    r"tren|trenes|treno|treni|trein|comboio|ferry|f[äa]hre|traghetto|h[oô]tels?|hotels?|hostel|airbnb|"
    r"booking|stay at|s[ée]jour|h[ée]bergement|g[iî]te|unterkunft|alojamiento|alloggio|verblijf|check-?in)\b",
    re.IGNORECASE,
)
_FLIGHT_NUMBER = re.compile(r"\b(?:[A-Z]{2}|[A-Z]\d|\d[A-Z]) ?\d{2,4}\b")
_DAY = timedelta(days=1)


@dataclass(frozen=True)
class Travel:
    """An event that may be part of a trip."""

    event: CalendarEventRow
    space_id: UUID
    # Of a trip of yours already, shown so that what is new joins it
    trip_id: UUID | None

    @property
    def digest(self) -> str:
        each = self.event
        when = (each.starts_at, each.ends_at, each.starts_on, each.ends_on)
        said = (each.title, each.place, each.description[:_WORDS_READ], *when)
        return hashlib.sha256("\x1f".join(map(str, said)).encode()).hexdigest()

    @property
    def words(self) -> str:
        each = self.event
        parts = (each.title, f"Place: {each.place}" if each.place else "", each.description[:_WORDS_READ])
        return "\n".join(part for part in parts if part.strip()) or "No title"

    def days(self, home: ZoneInfo) -> tuple[date, date]:
        """Its first and last day, as the model is told them."""
        each = self.event
        if each.starts_on is not None and each.ends_on is not None:
            return each.starts_on, each.ends_on - _DAY
        starts_at, ends_at = times_of(each, home)
        return starts_at.astimezone(home).date(), ends_at.astimezone(home).date()


def is_travel(event: CalendarEventRow, home: ZoneInfo) -> bool:
    if event.kind == EventKind.FROM_MAIL:
        return True
    if event.kind not in {EventKind.NORMAL, EventKind.OTHER} or event.series_id is not None:
        return False
    if _TRAVEL.search(event.title) or _FLIGHT_NUMBER.search(event.title):
        return True
    starts_at, ends_at = times_of(event, home)
    return bool(event.place.strip()) and has_a_night(Away(starts_at=starts_at, ends_at=ends_at), home)


async def travels(session: AsyncSession, home: ZoneInfo, now: datetime) -> list[Travel]:
    """Those to come, and those of a trip of yours that isn't over."""
    event = CalendarEventRow
    query = (
        select(event, Connection.space_id, TripEvent.trip_id)
        .join(CalendarRow, CalendarRow.id == event.calendar_id)
        .join(Connection, Connection.id == CalendarRow.connection_id)
        .outerjoin(TripEvent, TripEvent.event_id == event.id)
        .where(CalendarRow.role == Role.OWNER, ~event.made_by_jess, func.coalesce(event.reply, "") != "declined")
        .where(or_(event.ends_at > now, event.ends_on > now.astimezone(home).date()))
        .order_by(func.coalesce(event.starts_at, event.starts_on), event.id)
        .execution_options(populate_existing=True)
    )
    settled, found, seen = await settled_events(session), list[Travel](), set[tuple[str, datetime]]()
    for row, space_id, trip_id in (await session.execute(query)).all():
        if trip_id is None and (row.id in settled or not is_travel(row, home)):
            continue
        # The same booking in two calendars of yours
        same = (row.uid or str(row.id), times_of(row, home)[0])
        if same not in seen:
            seen.add(same)
            found.append(Travel(row, space_id, trip_id))
    return found[:MOST_EVENTS]


async def is_new(session: AsyncSession, found: Sequence[Travel]) -> bool:
    """Whether one of them wasn't read as it is now."""
    looked = select(TripLook.event_id, TripLook.digest)
    known = {event_id: digest for event_id, digest in await session.execute(looked)}  # noqa: C416 - typed rows
    return any(each.trip_id is None and known.get(each.event.id) != each.digest for each in found)


class SaidPart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    number: int
    part: Part


class SaidTrip(BaseModel):
    model_config = ConfigDict(extra="forbid")
    place: PlaceName
    time_zone: TimeZone
    first_day: date
    last_day: date
    events: list[SaidPart] = Field(min_length=1, max_length=MOST_EVENTS)


class SaidTrips(BaseModel):
    """What the model says of the events. No trip: an empty list."""

    model_config = ConfigDict(extra="forbid")
    trips: list[SaidTrip] = Field(max_length=MOST_EVENTS)


def parts_of(said: SaidTrip, found: Mapping[int, Travel]) -> tuple[PartOfTrip, ...]:
    """In order. When they are is the events' own, never the model's."""
    zone = ZoneInfo(said.time_zone)
    parts = [PartOfTrip.of(found[each.number].event, each.part, zone) for each in said.events]
    return tuple(sorted(parts, key=lambda each: (each.starts_at, str(each.event_id))))


def problem(answer: SaidTrips, numbers: Collection[int], found: Mapping[int, Travel], home: ZoneInfo) -> str | None:
    """What is wrong with it, for the model."""
    used = [each.number for trip in answer.trips for each in trip.events]
    if not set(used) <= set(numbers):
        return "`number` is the number of an event you were given"
    if len(used) != len(set(used)):
        return "An event is part of one trip at most, once"
    for trip in answer.trips:
        if away(parts_of(trip, found)) is None:
            return (
                f"Leave out the trip to {trip.place}: its events don't say when it starts and ends. It needs the way"
                " there or a stay, and the way back or a stay, in that order"
            )
        days = [found[each.number].days(home) for each in trip.events]
        first, last = min(each[0] for each in days), max(each[1] for each in days)
        if (trip.first_day, trip.last_day) != (first, last):
            return (
                f"The events of the trip to {trip.place} are from {first} to {last}: give those days, or other events"
            )
    return None
