"""
Travel in your calendars (features §7): each trip an event in a main calendar, busy, with Jess's mark and no guest.

The event says how you go and no more: never the words of what it is for, which may be someone else's.
"""

import uuid
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.writes import EventWrite, WritableCalendar
from jess.commands.calendars.writing import write_events
from jess.commands.layer import Actor, Command, Executed, execute
from jess.commands.places.lookup import Home
from jess.commands.planning.blocks import Placing, delete_events, place_events
from jess.commands.secrets.client import SecretsClient
from jess.commands.travel.between import Key
from jess.commands.travel.memory import RouteMemory
from jess.commands.travel.rows import TripRow
from jess.commands.travel.rules import TravelMode
from jess.commands.travel.situation import Situation, ToWrite
from jess.commands.travel.times import Travel
from jess.commands.travel.working_out import Leg, Ways, Whereabouts, work_out

TITLES = {
    TravelMode.BIKE: "Travel by bike",
    TravelMode.TRANSIT: "Travel by public transport",
    TravelMode.DRIVING: "Travel by car",
    TravelMode.WALKING: "Travel on foot",
    TravelMode.TAXI: "Travel by taxi",
}


@dataclass(frozen=True)
class Known:
    """What Google Maps answered, in this process alone (D89)."""

    memory: RouteMemory = field(default_factory=RouteMemory)
    home: Home = field(default_factory=Home)
    whereabouts: Whereabouts = field(default_factory=Whereabouts)


# Shared by the jobs and the API of this process
KNOWN = Known()


def ways_of(session: AsyncSession, client: SecretsClient, known: Known, home: str | None, now: datetime) -> Ways:
    return Ways(Travel(session, client, known.memory, known.home, now), known.whereabouts, home)


@dataclass(frozen=True)
class Change:
    """A trip as it is to be, None once gone, and as it was, None when new. `goes_in`: where its event is to be."""

    now: TripRow | None
    was: TripRow | None = None
    goes_in: WritableCalendar | None = None

    @property
    def touches(self) -> WritableCalendar | None:
        """The calendar written, None when only Jess's own row changes."""
        if self.now is not None and self.now.starts_at is not None:
            return self.goes_in
        return self.was.written_in if self.was else None


async def changes_for(
    ways: Ways, situation: Situation, each: ToWrite, asked: Mapping[Key, TravelMode] | None = None
) -> list[Change]:
    asked = situation.asked if asked is None else asked
    legs = await work_out(ways, each.between, asked)
    stops = [stop for stop in (each.between.before, each.between.after) if stop]
    goes_in = {stop.anchor: stop.goes_in for stop in stops}
    found = []
    for key in each.keys:
        was = situation.rows.get(key)
        found.append(Change(_row(key, legs[key], each.digest, asked.get(key), was), was, goes_in[key[0]]))
    return found


def _row(key: Key, leg: Leg, digest: str, asked: TravelMode | None, was: TripRow | None) -> TripRow:
    anchor, way = key
    return TripRow(
        id=was.id if was else uuid.uuid7(),
        way=way,
        calendar_id=anchor.calendar_id,
        event_id=anchor.event_id,
        block_id=anchor.block_id,
        made_from=digest,
        asked_mode=asked,
        **{name: getattr(leg, name) for name in Leg.__dataclass_fields__},
    )


async def write_changes(  # noqa: PLR0913 - what `write_events` takes
    session: AsyncSession,
    client: SecretsClient,
    changes: Sequence[Change],
    command: Callable[[tuple[TripRow, ...]], Command[None]],
    *,
    actor: Actor,
    now: datetime,
) -> Executed[None]:
    """The events, and `command` with the rows as they are then, as one change set."""
    writes, events = await _events(session, changes)
    rows = tuple(_linked(each, events) for each in changes if each.now is not None)
    made = command(tuple(row for row in rows if row is not None))
    if writes:
        return await write_events(session, client, writes, made, actor=actor, now=now)
    return await execute(session, made, actor=actor)


def _linked(change: Change, events: Mapping[UUID, str]) -> TripRow | None:
    if change.now is None or change.goes_in is None or change.now.id not in events:
        return change.now
    calendar, event_id = change.goes_in, events[change.now.id]
    event = {"account_id": calendar.account_id, "google_calendar_id": calendar.external_id, "google_event_id": event_id}
    return change.now.model_copy(update=event)


async def _events(session: AsyncSession, changes: Iterable[Change]) -> tuple[list[EventWrite], dict[UUID, str]]:
    """The writes, deletions first, and the event of each trip that has one."""
    gone: dict[WritableCalendar, list[str]] = {}
    placed: dict[WritableCalendar, list[Placing]] = {}
    for each in changes:
        now, was = each.now, each.was
        there = was.written_in if was else None
        event_id = was.google_event_id if was else None
        if now is not None and now.starts_at and now.ends_at and now.mode and each.goes_in:
            kept = event_id if there == each.goes_in else None
            place = Placing(now.id, now.id, TITLES[now.mode], now.starts_at, now.ends_at, kept)
            placed.setdefault(each.goes_in, []).append(place)
            event_id = None if kept else event_id
        if there is not None and event_id is not None:
            gone.setdefault(there, []).append(event_id)
    writes = [write for calendar, ids in gone.items() for write in await delete_events(session, calendar, ids)]
    events = {}
    for calendar, places in placed.items():
        for row_id, write in (await place_events(session, calendar, places)).items():
            writes.append(write)
            events[row_id] = write.event_id
    return writes, events


def without_events(changes: Collection[Change], held: Collection[str]) -> list[Change]:
    """Those whose event may be written."""
    return [each for each in changes if each.was is None or each.was.google_event_id not in held]
