"""
The engine of repeating series (tech §3.2): creating occurrences ahead, marking missed ones, and the zone of each.

The commands call it in their own change set (`jess.commands.series.commands`, `.occurrences`); so does the job each
occurrence's wake queues when it comes, which keeps a series going on its own.

- **Ahead:** a series on a schedule has its occurrences created up to `HORIZON` ahead, and always its next one, however
  far. After it was last done, only the next one, created when the last is done (D55).
- **Missed (D56):** still needed stays open until done, and never moves the next. Skip if missed: once the next one has
  come, an earlier one still open becomes missed.
- **Zones (tech §3.10):** follows me is the home zone until trips exist (M17), or the device's while none is set.
"""

import uuid
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from itertools import groupby
from operator import itemgetter
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, and_, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError
from jess.commands.series import clock
from jess.commands.series.rules import Slot, Unit, after_done, comes_at, slots
from jess.commands.settings import read_settings
from jess.db.series_models import Occurrence, Series
from jess.db.user import require_user

# How far ahead a series on a schedule has its occurrences
HORIZON = timedelta(weeks=4)
# A pass creates no more days once it made this many occurrences: a daily series after a long outage catches up over several passes
MAX_CREATED = 400


class Kind(StrEnum):
    SCHEDULE = "schedule"
    AFTER_DONE = "after_done"


class ZoneMode(StrEnum):
    FOLLOWS_ME = "follows_me"
    FIXED = "fixed"


class IfMissed(StrEnum):
    STILL_NEEDED = "still_needed"
    SKIP = "skip"


class OccurrenceStatus(StrEnum):
    OPEN = "open"
    DONE = "done"
    MISSED = "missed"
    SKIPPED = "skipped"


class Exception_(StrEnum):
    MOVED = "moved"
    CHANGED = "changed"


class NoTimeZoneError(CommandError):
    code = "no_time_zone"

    def __init__(self) -> None:
        super().__init__("Your home time zone isn't set: set it first, or give it a time zone of its own")


async def home_zone(session: AsyncSession) -> ZoneInfo:
    """Where "follows me" is: the home zone, or the device's while none is set. Never a guess: refused without."""
    settings = await read_settings(session)
    if (name := settings.home_time_zone or settings.time_zone) is None:
        raise NoTimeZoneError
    return ZoneInfo(name)


async def zone_of(session: AsyncSession, series: Series) -> ZoneInfo:
    if series.zone_mode == ZoneMode.FIXED and series.time_zone is not None:
        return ZoneInfo(series.time_zone)
    return await home_zone(session)


async def active_series(session: AsyncSession, item_id: UUID, *, lock: bool = False) -> Series | None:
    query = select(Series).where(Series.item_id == item_id, Series.stopped_at.is_(None))
    query = query.execution_options(populate_existing=True)
    return (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()


async def add_occurrence(session: AsyncSession, series: Series, slot: Slot, zone: ZoneInfo) -> None:
    day, at = slot
    await session.execute(
        insert(Occurrence).values(
            id=uuid.uuid7(),
            user_id=await require_user(session),
            series_id=series.id,
            scheduled_on=day,
            scheduled_time=at,
            due_on=day,
            due_time=at,
            due_at=comes_at(day, at, zone),
        )
    )


async def _scheduled(session: AsyncSession, series_id: UUID) -> set[Slot]:
    query = select(Occurrence.scheduled_on, Occurrence.scheduled_time).where(Occurrence.series_id == series_id)
    return {(day, at) for day, at in await session.execute(query)}


def open_after(series_id: UUID, now: datetime) -> ColumnElement[bool]:
    """The series' open occurrences still to come: what setting it again replaces."""
    return and_(Occurrence.series_id == series_id, Occurrence.status == OccurrenceStatus.OPEN, Occurrence.due_at > now)


async def _has_open_after(session: AsyncSession, series_id: UUID, now: datetime) -> bool:
    query = select(Occurrence.id).where(open_after(series_id, now))
    return (await session.execute(query.limit(1))).first() is not None


def passed(slot: Slot, zone: ZoneInfo, now: datetime) -> bool:
    """Whether an occurrence would be before now: one with no time, only once its day is over."""
    day, at = slot
    return day < now.astimezone(zone).date() or (at is not None and comes_at(day, at, zone) < now)


async def top_up(session: AsyncSession, series: Series, now: datetime, *, fresh: bool = False) -> int:
    """
    Create the series' occurrences on a schedule up to the horizon, and its next open one. Return how many.

    `fresh`: the series was just set or changed, so nothing before now is created; otherwise the days since the last
    one are, however late, so a missed one is known. A day is created whole, with all of its times.
    """
    assert series.rule is not None  # noqa: S101 - a schedule has its rule
    zone = await zone_of(session, series)
    today = now.astimezone(zone).date()
    scheduled = await _scheduled(session, series.id)
    last = None if fresh or not scheduled else max(day for day, _ in scheduled)
    has_next = await _has_open_after(session, series.id, now)
    created = 0
    for day, of_day in groupby(slots(series.rule, series.starts_on, series.times, after=last), key=itemgetter(0)):
        if (day > today + HORIZON and has_next) or created >= MAX_CREATED:
            break
        for slot in of_day:
            if slot in scheduled or (fresh and passed(slot, zone, now)):
                continue
            await add_occurrence(session, series, slot, zone)
            created += 1
            has_next = has_next or comes_at(*slot, zone) > now
    return created


async def mark_missed(session: AsyncSession, series: Series, now: datetime) -> int:
    """Skip if missed: an open one earlier than the last one that came becomes missed. Return how many."""
    came = select(func.max(Occurrence.due_at)).where(Occurrence.series_id == series.id, Occurrence.due_at <= now)
    statement = (
        update(Occurrence)
        .where(
            Occurrence.series_id == series.id,
            Occurrence.status == OccurrenceStatus.OPEN,
            Occurrence.due_at < came.scalar_subquery(),
        )
        .values(status=OccurrenceStatus.MISSED)
    )
    return (await session.execute(statement)).rowcount  # pyright: ignore[reportAttributeAccessIssue]


def interval_slot(series: Series, day: date) -> Slot:
    """An occurrence of a series repeating after it was last done, on a day: at its one time, if it has one."""
    return day, series.times[0] if series.times else None


async def next_after_done(session: AsyncSession, series: Series, done_at: datetime) -> None:
    """After it was last done: the next one, counted from the day it was done, in the series' zone."""
    assert series.every is not None  # noqa: S101 - an interval has both
    assert series.unit is not None  # noqa: S101
    zone = await zone_of(session, series)
    done_on = done_at.astimezone(zone).date()
    await add_occurrence(
        session, series, interval_slot(series, after_done(done_on, series.every, Unit(series.unit))), zone
    )


async def advance(session: AsyncSession, series: Series) -> int:
    """Bring the series up to now: its occurrences ahead, then the missed ones. Return how many rows it wrote."""
    if series.stopped_at is not None or series.kind != Kind.SCHEDULE:
        return 0
    now = clock.now()
    written = await top_up(session, series, now)
    if series.if_missed == IfMissed.SKIP:
        written += await mark_missed(session, series, now)
    return written


async def oldest_open(session: AsyncSession, item_id: UUID, *, lock: bool = False) -> Occurrence | None:
    """The item's oldest open occurrence, of its active series: what its lists show, and what ticking it finishes."""
    query = (
        select(Occurrence)
        .join(Series, Series.id == Occurrence.series_id)
        .where(Series.item_id == item_id, Series.stopped_at.is_(None), Occurrence.status == OccurrenceStatus.OPEN)
        .order_by(Occurrence.due_at, Occurrence.id)
        .limit(1)
        .execution_options(populate_existing=True)
    )
    return (await session.execute(query.with_for_update(of=Occurrence) if lock else query)).scalar_one_or_none()


def said_at(day: date, at: time | None) -> str:
    return day.isoformat() if at is None else f"{day.isoformat()} {at:%H:%M}"


def said(occurrence: Occurrence) -> str:
    """Which occurrence it is, in a change's summary: when the series gave it, for a moved one."""
    if occurrence.exception == Exception_.MOVED:
        return said_at(occurrence.scheduled_on, occurrence.scheduled_time)
    return said_at(occurrence.due_on, occurrence.due_time)


async def finish(session: AsyncSession, occurrence: Occurrence) -> None:
    """Tick one occurrence: done now. After it was last done, the next one counts from today; a schedule goes on."""
    done_at = clock.now()
    statement = update(Occurrence).where(Occurrence.id == occurrence.id)
    await session.execute(statement.values(status=OccurrenceStatus.DONE, done_at=done_at))
    series = await session.get(Series, occurrence.series_id, populate_existing=True)
    assert series is not None  # noqa: S101 - a key
    if series.kind == Kind.AFTER_DONE:
        await next_after_done(session, series, done_at)
    else:
        await top_up(session, series, done_at)
