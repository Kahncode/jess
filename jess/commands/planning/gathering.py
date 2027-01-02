"""
Everything a plan depends on, read at once from the database (features §7, tech §3.6): the week the solver takes.

The calendars were synced just before (`replanning`). Read twice for one moment with nothing changed in between, it is
equal: that is how a plan made meanwhile is known to be still right.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.objectives.weeks import WEEK, in_formats
from jess.commands.planning.away import kept_off, until_home
from jess.commands.planning.blocks import BlockNow
from jess.commands.planning.capacity import read_capacity
from jess.commands.planning.lengths import lengths, lengths_later
from jess.commands.planning.rules import Hours, as_spans, read_hours
from jess.commands.planning.sources import read_blocks, read_titles
from jess.commands.planning.taken import as_busy, for_every_space, taken_time
from jess.commands.planning.tasks import Wanted, read_wanted
from jess.commands.planning.trips import Places, read_places
from jess.commands.scheduling import spans
from jess.commands.scheduling.parts import Unmet
from jess.commands.series.rules import comes_at
from jess.commands.settings import read_settings
from jess.commands.time_off.off import Asking
from jess.commands.time_off.rules import TimeOffRules
from jess.commands.zones import current_zone
from jess.db.models import ChangeSet
from jess.db.planning_models import PlanRun
from jess.solver.types import Busy, Exempt, Span, Task, TaskBlock, Week

# How far ahead due dates are looked at: well within the copy of the calendars
LOOK_AHEAD = timedelta(days=180)
# The most weeks a plan covers, as the setting allows
MOST_WEEKS = 4
_DAY = timedelta(days=1)


@dataclass(frozen=True)
class Horizon:
    """The weeks planned, this one first, by their first and last days where you are."""

    first: date
    weeks: int
    zone: ZoneInfo

    @classmethod
    async def read(cls, session: AsyncSession, now: datetime) -> Horizon:
        """Raises `NoTimeZoneError` without a time zone."""
        zone = await current_zone(session)
        # `in_formats` finds the week whose middle is three days after the day it is given
        first = await in_formats(session, now.astimezone(zone).date() - timedelta(days=3))
        weeks = (await read_settings(session)).planning_weeks
        if (last := await _last_week_asked(session)) is not None and last > first:
            # The weekly review planned further: those weeks are planned from then on
            weeks = max(weeks, min((last - first).days // WEEK.days + 1, MOST_WEEKS))
        return cls(first, weeks, zone)

    @property
    def starts_at(self) -> datetime:
        return comes_at(self.first, None, self.zone)

    @property
    def next(self) -> date:
        """The first day of the first week that isn't planned."""
        return self.first + self.weeks * WEEK

    @property
    def ends_at(self) -> datetime:
        return comes_at(self.next, None, self.zone)

    @property
    def days(self) -> tuple[date, ...]:
        return tuple(self.first + index * _DAY for index in range(self.weeks * WEEK.days))


async def _last_week_asked(session: AsyncSession) -> date | None:
    """The last week a plan was asked for, unless it was refused, or you took it back."""
    undone = exists().where(ChangeSet.undoes == PlanRun.change_set_id)
    asked = select(func.max(PlanRun.week)).where(PlanRun.status.in_(("running", "planned")), ~undone)
    last = (await session.execute(asked)).scalar_one_or_none()
    return None if last is None else await in_formats(session, last)


@dataclass(frozen=True)
class Focus:
    """One task to place beside the plan as it is, with your yes to an exception to this rule."""

    item_id: UUID
    rule_id: UUID


@dataclass(frozen=True)
class Gathered:
    horizon: Horizon
    week: Week
    # What comes after the weeks planned, with what is left of it: only its due dates are looked at
    further: tuple[Task, ...]
    wanted: dict[UUID, Wanted]
    titles: dict[UUID, str]
    # The blocks a plan may move or remove; every other stays where it is
    movable: tuple[BlockNow, ...]
    # Those others of these weeks
    staying: tuple[BlockNow, ...]
    # The solver's rules by id: the rule of yours each one comes from. What you usually get done comes from none
    origins: dict[UUID, UUID]
    # Those with no time in common with who they need in these weeks: whose hours don't meet
    unmet: dict[UUID, Unmet]
    # Where all of it is: the week has no travel yet (`trips.with_travel`)
    places: Places
    # What your calendars have, never a trip Jess worked out: the week's taken time has those too, once it has travel
    events: tuple[Busy, ...]
    # As `Hours` has them
    off: Mapping[UUID, tuple[spans.Span, ...]] = field(default_factory=dict)
    asking: Mapping[UUID, tuple[Asking, ...]] = field(default_factory=dict)


async def gather(  # noqa: PLR0913, PLR0917 - what a run is asked for
    session: AsyncSession,
    now: datetime,
    held: Collection[str] = (),
    focus: Focus | None = None,
    week_asked: date | None = None,
    keep_day: date | None = None,
    *,
    own_words: bool = True,
    as_if: Mapping[UUID, TimeOffRules] | None = None,
) -> Gathered:
    """
    `held`: the events that can't be written, so their blocks stay.

    Raises `UnansweredError` when a rule in your own words wasn't asked about this week yet (`own_answers.answered`).

    `week_asked`: plan from that week on, by its first day. What is planned before it stays, and nothing is added there.
    `keep_day`: this day is to be kept to your limit, whatever is urgent.

    `own_words`: with your rules in your own words. Without, none has to be asked, and nothing may be placed.
    `as_if`: with these rules for these periods of time off, as if you had confirmed them.
    """
    horizon = await Horizon.read(session, now)
    first = horizon.first if week_asked is None else max(horizon.first, await in_formats(session, week_asked))
    from_at = max(now, comes_at(first, None, horizon.zone))
    weeks = max(1, (horizon.next - first) // WEEK)
    every = await until_home(session, await read_wanted(session, first, weeks, horizon.zone), now)
    blocks = await read_blocks(session, every, horizon.starts_at, now.astimezone(horizon.zone).date())
    minutes = lengths(list(every.values()), blocks, horizon.ends_at, now, skipped=lambda each: _later(each, horizon))
    # Never moved; or to do, with nothing to plan in these weeks: you put it on a day, or moved the rest to a later week
    staying = {each.id for each in every.values() if each.fixed or each.id not in minutes}
    movable = _movable(blocks, staying, held, horizon, from_at) if focus is None else ()
    staying_blocks = tuple(each for each in blocks if each not in movable and in_weeks(each, horizon))
    fixed = tuple(task_block(each) for each in staying_blocks)
    later = lengths_later(list(every.values()), blocks, horizon.ends_at, now, lambda each: _later(each, horizon))
    further = later if focus is None else {}
    if focus is not None:
        minutes = _only(focus, minutes, fixed, now)
    until = _look_until(every, horizon, now)
    ids = {*minutes, *(each.task_id for each in fixed)}
    events = await taken_time(session, horizon.starts_at, until)
    every_id = {*ids, *further}
    kept = {"keep_day": keep_day, "own_words": own_words, "wanted": every, "as_if": as_if}
    hours = await read_hours(session, every_id, horizon.days, until, now, horizon.zone, events, **kept)
    busy = for_every_space(events)
    taken = spans.merged(spans.Span(each.starts_at, each.ends_at) for each in busy)
    within = spans.Span(from_at, max(from_at, until)) if from_at > now else None
    room = _Room(every, hours.allowed, horizon, taken, await kept_off(session, now), within)
    week = Week(
        period=Span(starts_at=horizon.starts_at, ends_at=horizon.ends_at),
        now=now,
        tasks=room.tasks(minutes),
        busy=as_busy(busy),
        pinned=fixed,
        current=tuple(task_block(each) for each in movable if each.item_id in minutes),
        rules=(*hours.rules, *await read_capacity(session, every, horizon.days, horizon.zone)),
        exceptions=hours.exceptions | _yes(focus, hours),
    )
    titles = await read_titles(session, {*ids, *(each.item_id for each in movable)})
    places = await read_places(session, week, {each.id: each.item_id for each in movable})
    left = room.tasks(further)
    what = (horizon, week, left, every, titles, movable, staying_blocks)
    return Gathered(*what, hours.origins, hours.unmet, places, week.busy, hours.off, hours.asking)


def _later(wanted: Wanted, horizon: Horizon) -> bool:
    """It comes, or you moved it, after the weeks planned."""
    return wanted.from_at is not None and wanted.from_at >= horizon.ends_at


def _movable(
    blocks: Collection[BlockNow], staying: Collection[UUID], held: Collection[str], horizon: Horizon, after: datetime
) -> tuple[BlockNow, ...]:
    return tuple(
        each
        for each in blocks
        if each.kind == "work"
        and not each.pinned
        and each.starts_at is not None
        and after < each.starts_at < horizon.ends_at
        and each.item_id not in staying
        and each.event_id not in held
    )


def in_weeks(block: BlockNow, horizon: Horizon) -> bool:
    if block.starts_at is None or block.ends_at is None:
        return False
    return block.starts_at < horizon.ends_at and block.ends_at > horizon.starts_at


def task_block(block: BlockNow) -> TaskBlock:
    """A block at times, as the solver takes it."""
    assert block.starts_at is not None  # noqa: S101 - only those at times are given
    assert block.ends_at is not None  # noqa: S101
    return TaskBlock(task_id=block.item_id, starts_at=block.starts_at, ends_at=block.ends_at)


def _only(
    focus: Focus, minutes: dict[UUID, int | None], fixed: tuple[TaskBlock, ...], now: datetime
) -> dict[UUID, int | None]:
    """The task alone has something left to place; those with blocks are there for what comes after them."""
    planned: dict[UUID, int | None] = {}
    for each in fixed:
        if each.task_id in minutes and each.ends_at > now:
            length = int((each.ends_at - each.starts_at).total_seconds()) // 60
            planned[each.task_id] = (planned.get(each.task_id) or 0) + max(1, length)
    if focus.item_id in minutes:
        planned[focus.item_id] = minutes[focus.item_id]
    return planned


def _yes(focus: Focus | None, hours: Hours) -> frozenset[Exempt]:
    if focus is None:
        return frozenset()
    made = [each for each, rule_id in hours.origins.items() if rule_id == focus.rule_id]
    return frozenset(Exempt(rule_id=each, task_id=focus.item_id) for each in made)


def _look_until(every: dict[UUID, Wanted], horizon: Horizon, now: datetime) -> datetime:
    last = max((each.due_at for each in every.values() if each.due_at), default=horizon.ends_at)
    return max(horizon.ends_at, min(last, now + LOOK_AHEAD))


@dataclass(frozen=True)
class _Room:
    """What says when each task can be."""

    every: Mapping[UUID, Wanted]
    hours: Mapping[UUID, tuple[spans.Span, ...]]
    horizon: Horizon
    busy: tuple[spans.Span, ...]
    avoided: Mapping[UUID, tuple[spans.Span, ...]]
    # The time from the week asked for on. None: from now
    within: spans.Span | None

    def tasks(self, minutes: Mapping[UUID, int | None]) -> tuple[Task, ...]:
        return tuple(_task(self.every[each], length, self._allowed(each)) for each, length in minutes.items())

    def _allowed(self, each: UUID) -> tuple[spans.Span, ...]:
        where = _allowed(self.every[each], self.hours[each], self.horizon, self.busy, self.avoided.get(each, ()))
        return where if self.within is None else spans.meeting(where, (self.within,))


def _allowed(
    wanted: Wanted,
    hours: tuple[spans.Span, ...],
    horizon: Horizon,
    busy: tuple[spans.Span, ...],
    avoided: tuple[spans.Span, ...],
) -> tuple[spans.Span, ...]:
    """From when it comes. After the weeks planned, up to its due date and in free time: whether it can wait."""
    if not hours:
        return ()
    starts_at, ends_at = max(hours[0].starts_at, wanted.from_at or hours[0].starts_at), horizon.ends_at
    here = spans.meeting(hours, (spans.Span(starts_at, ends_at),)) if starts_at < ends_at else ()
    if wanted.due_at is not None and wanted.due_at > ends_at:
        after = spans.meeting(hours, (spans.Span(max(starts_at, ends_at), wanted.due_at),))
        here += spans.without(after, busy)
    return spans.without(here, avoided)


def _task(wanted: Wanted, minutes: int | None, allowed: tuple[spans.Span, ...]) -> Task:
    return Task(
        id=wanted.id,
        minutes=minutes,
        allowed=as_spans(allowed),
        due=wanted.due_at,
        priority=wanted.priority,
        splittable=wanted.splittable or wanted.has_tasks,
        waits_for=wanted.waits_for,
        objective=wanted.objective,
        part_of=wanted.part_of,
    )
