"""Each day of the Week (features §19b): your windows as they fall on it, and the time it has left."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import Row, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.busy import covered_period
from jess.commands.calendars.markers import changes_marker
from jess.commands.items.common import Status
from jess.commands.planning.away import days_travelling
from jess.commands.planning.result import RefusedError
from jess.commands.planning.taken import for_every_space, taken_time
from jess.commands.scheduling import spans
from jess.commands.scheduling.can_happen import Book, read_book
from jess.commands.scheduling.inheritance import read_hours_rules
from jess.commands.scheduling.kinds import BreakPerHourRule, LimitDayRule, LimitTravelDayRule
from jess.commands.scheduling.rules import list_rules
from jess.commands.scheduling.scope import ScopeView
from jess.commands.scheduling.spans import MIDNIGHT, Span
from jess.commands.series.rules import comes_at
from jess.commands.time_off.off import Off, OffTimes, off_times
from jess.commands.zones import NoTimeZoneError, current_zone
from jess.db.item_models import Item
from jess.db.planning_models import PlannedBlock, TravelBlock
from jess.providers.events import Period

_DAY, _HOUR = timedelta(days=1), 60
# As blocks are placed
_STEP = 5
type _Spans = tuple[Span, ...]


class DayWindow(BaseModel):
    """One stretch of a window on that day."""

    window_id: UUID
    name: str
    starts_at: datetime
    ends_at: datetime


class PlanDay(BaseModel):
    day: date
    # From now on. None: it is over, has no window, or your calendars don't tell
    spare_minutes: int | None
    windows: list[DayWindow]
    # What you are off from on it, and why
    off: list[Off]


@dataclass(frozen=True)
class _Taken:
    # All that has your time
    all: _Spans
    # What counts as work: planned tasks and meetings
    work: _Spans
    tasks: _Spans
    covers: Period


async def read_days(session: AsyncSession, first: date, last: date, now: datetime) -> list[PlanDay]:
    days = [first + index * _DAY for index in range((last - first).days + 1)]
    try:
        zone = await current_zone(session)
    except NoTimeZoneError:
        return [PlanDay(day=day, spare_minutes=None, windows=[], off=[]) for day in days]
    period = Period(starts_at=comes_at(first, None, zone), ends_at=comes_at(last + _DAY, None, zone))
    book = await read_book(session, period, await read_hours_rules(session), [])
    off = await off_times(session, Span(period.starts_at, period.ends_at), zone)
    taken, limits = await _taken(session, period, off), await _Limits.read(session, first, last)
    found = []
    for day in days:
        whole = _whole(day, zone)
        windows = _windows_on(book, whole)
        spare = None
        known = taken and taken.covers.starts_at <= whole.starts_at and whole.ends_at <= taken.covers.ends_at
        if windows and taken and known and whole.ends_at > now:
            open_ = spans.merged(Span(each.starts_at, each.ends_at) for each in windows)
            left = spans.meeting(open_, (Span(max(now, whole.starts_at), whole.ends_at),))
            spare = limits.spare(day, zone, spans.without(left, taken.all), taken)
        found.append(PlanDay(day=day, spare_minutes=spare, windows=windows, off=off.within(whole)))
    return found


def _whole(day: date, zone: ZoneInfo) -> Span:
    return Span(comes_at(day, None, zone), comes_at(day + _DAY, None, zone))


def _windows_on(book: Book, whole: Span) -> list[DayWindow]:
    found = [
        DayWindow(window_id=each.id, name=each.name, starts_at=span.starts_at, ends_at=span.ends_at)
        for each in book.windows.values()
        for span in spans.meeting(book.asked.windows((each.id,)), (whole,))
    ]
    return sorted(found, key=lambda each: (each.starts_at, each.ends_at, each.name))


async def _taken(session: AsyncSession, period: Period, off: OffTimes) -> _Taken | None:
    """None while a calendar can't be read: the time left isn't known then."""
    covers = await covered_period(session)
    if covers is None or await changes_marker(session) is None:
        return None
    starts_at, ends_at = max(period.starts_at, covers.starts_at), min(period.ends_at, covers.ends_at)
    if starts_at >= ends_at:
        return None
    try:
        busy = for_every_space(await taken_time(session, starts_at, ends_at))
    except RefusedError:
        return None
    # A finished task's blocks to come are freed, and those that passed took their time
    row = PlannedBlock
    blocks = select(row.starts_at, row.ends_at).join(Item, Item.id == row.item_id)
    blocks = blocks.where(row.starts_at < ends_at, row.ends_at > starts_at, Item.status != Status.DROPPED)
    planned = _spans(await session.execute(blocks))
    trip = TravelBlock
    trips = select(trip.starts_at, trip.ends_at).where(trip.starts_at < ends_at, trip.ends_at > starts_at)
    meetings = [Span(each.starts_at, each.ends_at) for each in busy if not each.out_of_office]
    away = [Span(each.starts_at, each.ends_at) for each in busy if each.out_of_office]
    work = spans.merged([*planned, *meetings])
    every = spans.merged([*work, *away, *off.everywhere, *_spans(await session.execute(trips))])
    return _Taken(every, work, spans.merged(planned), covers)


def _spans(rows: Iterable[Row[datetime | None, datetime | None]]) -> list[Span]:
    return [Span(starts_at, ends_at) for starts_at, ends_at in rows if starts_at and ends_at]


@dataclass(frozen=True)
class _Limits:
    """How full a day gets (D85): the rules on everything alone."""

    days: tuple[LimitDayRule, ...]
    # Of planned tasks, on the days you travel
    travelling: dict[date, int]
    # The break each hour of work earns, by the strictest rule
    break_minutes: int

    @classmethod
    async def read(cls, session: AsyncSession, first: date, last: date) -> _Limits:
        rules = [each.parameters for each in await list_rules(session) if each.applies_to == ScopeView()]
        breaks = [each.break_minutes for each in rules if isinstance(each, BreakPerHourRule)]
        limits = [each for each in rules if isinstance(each, LimitDayRule) and each.minutes is not None]
        few = [each.minutes for each in rules if isinstance(each, LimitTravelDayRule)]
        days = dict.fromkeys(await days_travelling(session, first, last), min(few)) if few else {}
        return cls(tuple(limits), days, max(breaks, default=0))

    def spare(self, day: date, zone: ZoneInfo, free: _Spans, taken: _Taken) -> int:
        """The free time, and no more than each limit leaves for work with the breaks it earns."""
        work = taken.work
        most = _minutes(free)
        for each in self.days:
            starts_at = comes_at(day, each.starts or MIDNIGHT, zone)
            ends = each.ends or MIDNIGHT
            ends_at = comes_at(day + _DAY if ends == MIDNIGHT else day, ends, zone)
            if each.minutes is None or starts_at >= ends_at:
                continue
            within = (Span(starts_at, ends_at),)
            left = each.minutes * _HOUR // (_HOUR + self.break_minutes) - _minutes(spans.meeting(work, within))
            inside = _minutes(spans.meeting(free, within))
            most = min(most, _minutes(free) - inside + min(inside, max(0, left)))
        if day in self.travelling:
            whole = _whole(day, zone)
            most = min(most, max(0, self.travelling[day] - _minutes(spans.meeting(taken.tasks, (whole,)))))
        return most // _STEP * _STEP


def _minutes(found: _Spans) -> int:
    return sum(int((each.ends_at - each.starts_at).total_seconds()) // 60 for each in found)
