"""One day of a time zone, from its midnight to the next: it lasts 23 or 25 hours when the clocks change."""

from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from typing import NamedTuple
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.busy import BusyRefused, copied_busy_time
from jess.commands.calendars.days import zone_or_utc
from jess.commands.calendars.views import CalendarEventView, CalendarHealth, read_period
from jess.commands.day.finished import Finished, read_finished
from jess.commands.items.common import Preset, Status
from jess.commands.items.projects import project_of
from jess.commands.planning.taken import for_every_space
from jess.commands.scheduling import spans
from jess.commands.scheduling.windows import list_windows
from jess.commands.series.engine import NoTimeZoneError
from jess.commands.series.rules import comes_at
from jess.commands.series.views import OccurrenceView, current_occurrences
from jess.commands.time_off.off import Off, off_times
from jess.commands.travel.views import TripView, read_trips
from jess.db.item_models import Item
from jess.db.planning_models import PlannedBlock
from jess.providers.events import Period


class DayTask(BaseModel):
    """Time planned for a task in the day: at times, or on the day alone."""

    # Its block's, also once finishing the task took it away
    id: UUID
    item_id: UUID
    title: str
    preset: Preset
    project: str | None
    starts_at: datetime | None
    ends_at: datetime | None
    done: bool
    # The change set that finished it, for its undo. None when it was finished another day
    finished_by: UUID | None
    # A repeating one's current time: the one ticking it finishes
    occurrence: OccurrenceView | None


class FreeTime(BaseModel):
    starts_at: datetime
    ends_at: datetime


class DayView(BaseModel):
    day: date
    # As in `/api/calendar/events`
    events: list[CalendarEventView]
    calendars: list[CalendarHealth]
    trips: list[TripView]
    # The earliest first, then those on the day alone
    tasks: list[DayTask]
    # What nothing takes in your windows. None when that isn't known: no windows, or a calendar that can't be read
    free: list[FreeTime] | None
    # What you are off from in it, and why
    off: list[Off]


async def read_day(session: AsyncSession, day: date, zone: ZoneInfo) -> DayView:
    whole = spans.Span(comes_at(day, None, zone), comes_at(day + timedelta(days=1), None, zone))
    period = Period(starts_at=whole.starts_at, ends_at=whole.ends_at)
    calendar, trips = await read_period(session, period), await read_trips(session, period)
    tasks = await _read_tasks(session, day, whole)
    taken = [spans.Span(each.starts_at, each.ends_at) for each in trips if each.starts_at and each.ends_at]
    taken += [
        spans.Span(each.starts_at, each.ends_at) for each in tasks if each.starts_at and each.ends_at and not each.done
    ]
    home = await zone_or_utc(session)
    off = await off_times(session, whole, home)
    unread = any(each.problem is not None for each in calendar.calendars)
    free = None if unread else await _free(session, period, whole, [*taken, *off.everywhere])
    shown = {"events": calendar.events, "calendars": calendar.calendars, "trips": trips, "tasks": tasks}
    return DayView(day=day, **shown, free=free, off=off.within(whole))


async def _read_tasks(session: AsyncSession, day: date, whole: spans.Span) -> list[DayTask]:
    finished = await read_finished(session, whole)
    row = PlannedBlock
    here = or_(and_(row.starts_at < whole.ends_at, row.ends_at > whole.starts_at), row.on_date == day)
    query = select(row.id, row.item_id, row.starts_at, row.ends_at).where(here)
    blocks = {each.id: _Block(*each) for each in await session.execute(query)}
    for each in _freed(finished, day, whole):
        blocks.setdefault(each.id, each)
    ids = {each.item_id for each in blocks.values()}
    known = select(Item).where(Item.id.in_(ids), Item.status != Status.DROPPED)
    items = {
        each.id: each for each in (await session.execute(known.execution_options(populate_existing=True))).scalars()
    }
    occurrences = await current_occurrences(session, list(items))
    projects = {each.parent_id: await project_of(session, each.parent_id) for each in items.values()}
    return [
        DayTask(
            id=each.id,
            item_id=item.id,
            title=item.title,
            preset=Preset(item.preset),
            project=projects[item.parent_id],
            starts_at=each.starts_at,
            ends_at=each.ends_at,
            done=(done := item.status == Status.DONE or _time_is_done(each, finished)),
            finished_by=finished.by_item[item.id].change_set_id if done and item.id in finished.by_item else None,
            occurrence=occurrences.get(item.id),
        )
        for each in sorted(blocks.values(), key=lambda each: (each.starts_at or whole.ends_at, each.id))
        if (item := items.get(each.item_id)) is not None
    ]


class _Block(NamedTuple):
    id: UUID
    item_id: UUID
    starts_at: datetime | None
    ends_at: datetime | None
    # Finishing its task took it away
    freed: bool = False


def _freed(finished: Finished, day: date, whole: spans.Span) -> Iterable[_Block]:
    for each in finished.blocks:
        ids = UUID(each["id"]), UUID(each["item_id"])
        if each["on_date"] is not None:
            if date.fromisoformat(each["on_date"]) == day:
                yield _Block(*ids, None, None, freed=True)
            continue
        starts_at, ends_at = (datetime.fromisoformat(each[at]).astimezone(UTC) for at in ("starts_at", "ends_at"))
        if starts_at < whole.ends_at and ends_at > whole.starts_at:
            yield _Block(*ids, starts_at, ends_at, freed=True)


def _time_is_done(block: _Block, finished: Finished) -> bool:
    """A repeating item stays open: its block is done once one of its times was finished, unless it is for a later one."""
    if (finish := finished.by_item.get(block.item_id)) is None:
        return False
    return block.freed or block.starts_at is None or block.starts_at <= finish.at


async def _free(
    session: AsyncSession, period: Period, whole: spans.Span, taken: list[spans.Span]
) -> list[FreeTime] | None:
    windows, home = await list_windows(session), await zone_or_utc(session)
    if not windows:
        return None
    try:
        busy = await copied_busy_time(session, period)
    except NoTimeZoneError:
        return None
    if isinstance(busy, BusyRefused):
        return None
    hours = spans.merged(
        span
        for each in windows
        for span in spans.spans_of(each.hours.on, ZoneInfo(each.time_zone) if each.time_zone else home, whole)
    )
    taken = [*taken, *(spans.Span(each.starts_at, each.ends_at) for each in for_every_space(busy.ranges))]
    return [
        FreeTime(starts_at=each.starts_at, ends_at=each.ends_at) for each in spans.without(hours, spans.merged(taken))
    ]
