"""What a meeting that isn't agreed yet has to fit in: everything planned stays where it is."""

import uuid
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from uuid import UUID, uuid7

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.objectives.weeks import WEEK, in_formats
from jess.commands.planning.gathering import Gathered, Horizon, in_weeks, task_block
from jess.commands.planning.rules import as_spans, read_hours
from jess.commands.planning.sources import read_blocks
from jess.commands.planning.taken import taken_time
from jess.commands.planning.trips import read_places, with_travel
from jess.commands.scheduling import spans
from jess.commands.scheduling.inheritance import Placed
from jess.commands.scheduling.opening import list_opening_hours
from jess.commands.scheduling.parts import NamedPerson
from jess.commands.secrets.client import SecretsClient
from jess.commands.series.engine import home_zone
from jess.commands.series.rules import comes_at
from jess.commands.travel.physical import physical_place
from jess.commands.travel.stops import PlaceOf
from jess.solver.types import Busy, Gap, LongestTask, Rule, Span, Task, Week

_DAY, _HALF_WEEK = timedelta(days=1), timedelta(days=3)


@dataclass(frozen=True)
class Meeting:
    minutes: int
    space_id: UUID
    # From the first day to the last, where you are
    first: date
    last: date
    people: tuple[NamedPerson, ...] = ()
    # Where you go for it. None: nowhere
    place: str | None = None


@dataclass(frozen=True)
class Around:
    """The meeting is the one task of the week, whose id this is."""

    meeting_id: UUID
    gathered: Gathered
    # Those it is with whose hours are known
    with_hours: frozenset[UUID] = frozenset()


async def gather_around(session: AsyncSession, client: SecretsClient, meeting: Meeting, now: datetime) -> Around:
    """
    The calendars were synced just before.

    Raises `RefusedError` when one can't be read, or a rule in your own words wasn't asked yet, and `NoTimeZoneError`
    without a time zone.

    The weeks are whole, so that a weekly limit counts all of its week.
    """
    zone, meeting_id = await home_zone(session), uuid7()
    first = await in_formats(session, meeting.first - _HALF_WEEK)
    horizon = Horizon(first, (meeting.last - first) // WEEK + 1, zone)
    every = await read_blocks(session, (), horizon.starts_at, now.astimezone(zone).date())
    blocks = tuple(each for each in every if in_weeks(each, horizon))
    placed = Placed(meeting_id, meeting.space_id, None, None, (), meeting.people)
    ids = {each.item_id for each in blocks}
    taken = await taken_time(session, horizon.starts_at, horizon.ends_at)
    hours = await read_hours(session, ids, horizon.days, horizon.ends_at, now, zone, taken, also=(placed,))
    asked = spans.Span(comes_at(meeting.first, None, zone), comes_at(meeting.last + _DAY, None, zone))
    allowed = as_spans(spans.meeting(hours.allowed[meeting_id], (asked,)))
    busy = tuple(
        Busy(starts_at=each.starts_at, ends_at=each.ends_at, is_meeting=not each.out_of_office) for each in taken
    )
    week = Week(
        period=Span(starts_at=horizon.starts_at, ends_at=horizon.ends_at),
        now=now,
        tasks=(Task(id=meeting_id, minutes=meeting.minutes, allowed=allowed),),
        busy=busy,
        pinned=tuple(task_block(each) for each in blocks),
        rules=rules_for(meeting_id, hours.rules),
    )
    places = await read_places(session, week, {})
    address = physical_place(meeting.place) if meeting.place else None
    if address is not None:
        places = replace(places, tasks={meeting_id: PlaceOf(address)})
    week = await with_travel(session, client, week, places)
    people = {each.id for each in meeting.people}
    known = {each.person_id for each in await list_opening_hours(session)} & people
    gathered = Gathered(horizon, week, (), {}, {}, (), blocks, hours.origins, hours.unmet, places, busy)
    return Around(meeting_id, gathered, frozenset(each for each in known if each))


def rules_for(meeting_id: UUID, rules: tuple[Rule, ...]) -> tuple[Rule, ...]:
    """
    Your rules as they hold for a meeting, which isn't a task.

    The gap you want after each meeting is after this one too. The most you work on one task in one go isn't about it.
    """
    gaps = [
        each.model_copy(update={"id": uuid.uuid5(each.id, "meeting"), "tasks": frozenset({meeting_id})})
        for each in rules
        if isinstance(each, Gap) and each.tasks is None
    ]
    return (*(each for each in rules if not isinstance(each, LongestTask)), *gaps)
