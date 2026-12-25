"""
Everything a plan depends on, read at once from the database (features §7, tech §3.6): the week the solver takes.

The calendars were synced just before (`replanning`). Read twice for one moment with nothing changed in between, it is
equal: that is how a plan made meanwhile is known to be still right.
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.objectives.weeks import WEEK, in_formats
from jess.commands.planning.blocks import BlockNow
from jess.commands.planning.lengths import lengths, lengths_later
from jess.commands.planning.rules import Hours, as_spans, read_hours
from jess.commands.planning.taken import avoided_times, taken_time
from jess.commands.planning.tasks import Wanted, read_wanted
from jess.commands.planning.trips import Places, read_places
from jess.commands.scheduling import spans
from jess.commands.series.engine import home_zone
from jess.commands.series.rules import comes_at
from jess.commands.settings import read_settings
from jess.db.item_models import Item
from jess.db.planning_models import PlannedBlock
from jess.solver.types import Busy, Exempt, Span, Task, TaskBlock, Week

# How far ahead due dates are looked at: well within the copy of the calendars
LOOK_AHEAD = timedelta(days=180)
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
        zone = await home_zone(session)
        # `in_formats` finds the week whose middle is three days after the day it is given
        first = await in_formats(session, now.astimezone(zone).date() - timedelta(days=3))
        return cls(first, (await read_settings(session)).planning_weeks, zone)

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
    # The solver's rules by id: the rule of yours each one comes from
    origins: dict[UUID, UUID]
    # Where all of it is: the week has no travel yet (`trips.with_travel`)
    places: Places


async def gather(
    session: AsyncSession, now: datetime, held: Collection[str] = (), focus: Focus | None = None
) -> Gathered:
    """`held`: the events that can't be written, so their blocks stay."""
    horizon = await Horizon.read(session, now)
    every = {each.id: each for each in await read_wanted(session, horizon.first, horizon.weeks, horizon.zone)}
    blocks = await _read_blocks(session, every, horizon, now)
    minutes = lengths(list(every.values()), blocks, horizon.ends_at, now, skipped=lambda each: _later(each, horizon))
    # Never moved; or to do, with nothing to plan in these weeks: you put it on a day, or moved the rest to a later week
    staying = {each.id for each in every.values() if each.fixed or each.id not in minutes}
    movable = _movable(blocks, staying, held, horizon, now) if focus is None else ()
    fixed = tuple(_task_block(each) for each in blocks if each not in movable and _in_weeks(each, horizon))
    further: dict[UUID, int] = {}
    if focus is not None:
        minutes = _only(focus, minutes, fixed, now)
    else:
        further = lengths_later(list(every.values()), blocks, horizon.ends_at, now, lambda each: _later(each, horizon))
    until = _look_until(every, horizon, now)
    ids = {*minutes, *(each.task_id for each in fixed)}
    hours = await read_hours(session, {*ids, *further}, horizon.days, until, now, horizon.zone)
    busy = await taken_time(session, horizon.starts_at, until)
    avoided = await avoided_times(session, now)
    later = spans.merged(spans.Span(each.starts_at, each.ends_at) for each in busy)

    def task(each: UUID, length: int | None) -> Task:
        where = _allowed(every[each], hours.allowed[each], horizon, later, avoided.get(each, ()))
        return _task(every[each], length, where)

    week = Week(
        period=Span(starts_at=horizon.starts_at, ends_at=horizon.ends_at),
        now=now,
        tasks=tuple(task(*each) for each in minutes.items()),
        busy=tuple(
            Busy(starts_at=each.starts_at, ends_at=each.ends_at, is_meeting=not each.out_of_office) for each in busy
        ),
        pinned=fixed,
        current=tuple(_task_block(each) for each in movable if each.item_id in minutes),
        rules=hours.rules,
        exceptions=hours.exceptions | _yes(focus, hours),
    )
    titles = await _titles(session, {*ids, *(each.item_id for each in movable)})
    left = tuple(task(*each) for each in further.items())
    places = await read_places(session, week, {each.id: each.item_id for each in movable})
    return Gathered(horizon, week, left, every, titles, movable, hours.origins, places)


def _later(wanted: Wanted, horizon: Horizon) -> bool:
    """It comes, or you moved it, after the weeks planned."""
    return wanted.from_at is not None and wanted.from_at >= horizon.ends_at


def _movable(
    blocks: Collection[BlockNow], staying: Collection[UUID], held: Collection[str], horizon: Horizon, now: datetime
) -> tuple[BlockNow, ...]:
    return tuple(
        each
        for each in blocks
        if each.kind == "work"
        and not each.pinned
        and each.starts_at is not None
        and now < each.starts_at < horizon.ends_at
        and each.item_id not in staying
        and each.event_id not in held
    )


def _in_weeks(block: BlockNow, horizon: Horizon) -> bool:
    if block.starts_at is None or block.ends_at is None:
        return False
    return block.starts_at < horizon.ends_at and block.ends_at > horizon.starts_at


def _task_block(block: BlockNow) -> TaskBlock:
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


async def _read_blocks(
    session: AsyncSession, every: Collection[UUID], horizon: Horizon, now: datetime
) -> list[BlockNow]:
    """The blocks of this week and later ones, and all those of what is to be planned. Travel is in your calendar, as busy."""
    row, today = PlannedBlock, now.astimezone(horizon.zone).date()
    query = (
        select(row)
        .where(or_(row.on_date.is_(None), row.on_date >= today))
        .where(or_(row.ends_at > horizon.starts_at, row.on_date >= today, row.item_id.in_(every)))
        .order_by(row.starts_at, row.id)
        .execution_options(populate_existing=True)
    )
    names = ("id", "item_id", "kind", "starts_at", "ends_at", "on_date", "pinned")
    return [
        BlockNow(**{name: getattr(each, name) for name in names}, event_id=each.google_event_id)
        for each in (await session.execute(query)).scalars()
    ]


async def _titles(session: AsyncSession, ids: Collection[UUID]) -> dict[UUID, str]:
    query = select(Item.id, Item.title).where(Item.id.in_(ids))
    return {row.id: row.title for row in await session.execute(query)}
