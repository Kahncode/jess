"""
When each space is off, and why: time off, and the public holidays for work (features §7b).

Only what an event or a calendar there is now says: time off whose calendar is no longer connected says nothing.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from functools import cached_property
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import times_of
from jess.commands.scheduling import spans
from jess.commands.series.rules import comes_at
from jess.commands.spaces import is_work
from jess.commands.time_off.holidays import Holiday, read_holidays
from jess.db.calendar_models import CalendarEventRow
from jess.db.connection_models import CalendarRow
from jess.db.models import Space
from jess.db.time_off_models import TimeOff


class WhyOff(StrEnum):
    TIME_OFF = "time_off"
    HOLIDAY = "holiday"


class Off(BaseModel):
    """A time a space is off. `title`: its event's, or the holiday's name."""

    # The event it is, in Jess's copy of the calendar. None: a holiday, which several calendars may have
    event_id: UUID | None = None
    space_id: UUID
    space: str
    why: WhyOff
    title: str
    starts_at: datetime
    ends_at: datetime


@dataclass(frozen=True)
class OffTimes:
    """Every time a space is off in a period, whole, the earliest first."""

    found: tuple[Off, ...] = ()
    spaces: frozenset[UUID] = field(default_factory=frozenset)

    @cached_property
    def by_space(self) -> Mapping[UUID, tuple[spans.Span, ...]]:
        times: dict[UUID, list[spans.Span]] = defaultdict(list)
        for each in self.found:
            times[each.space_id].append(spans.Span(each.starts_at, each.ends_at))
        return {space_id: spans.merged(each) for space_id, each in times.items()}

    def of(self, space_id: UUID) -> tuple[spans.Span, ...]:
        return self.by_space.get(space_id, ())

    @cached_property
    def everywhere(self) -> tuple[spans.Span, ...]:
        """When every space is off."""
        each = [self.of(space_id) for space_id in sorted(self.spaces)]
        together = each[0] if each else ()
        for one in each[1:]:
            together = spans.meeting(together, one)
        return together

    def within(self, span: spans.Span) -> list[Off]:
        return [each for each in self.found if each.starts_at < span.ends_at and each.ends_at > span.starts_at]


async def off_times(session: AsyncSession, within: spans.Span, zone: ZoneInfo) -> OffTimes:
    """No rules of a period are acted on yet, so each one is fully off, confirmed or not."""
    names = dict((await session.execute(select(Space.id, Space.name))).all())
    found = [*await _periods(session, within, zone, names)]
    holidays = await read_holidays(session, _first(within, zone), _last(within, zone))
    found += _holidays(holidays, names, zone)
    return OffTimes(tuple(sorted(found, key=lambda e: (e.starts_at, e.ends_at, e.space_id))), frozenset(names))


def _first(within: spans.Span, zone: ZoneInfo) -> date:
    return within.starts_at.astimezone(zone).date()


def _last(within: spans.Span, zone: ZoneInfo) -> date:
    return within.ends_at.astimezone(zone).date()


async def _periods(
    session: AsyncSession, within: spans.Span, zone: ZoneInfo, names: Mapping[UUID, str]
) -> Iterable[Off]:
    row, event = TimeOff, CalendarEventRow
    connected = exists().where(CalendarRow.external_id == row.calendar_id)
    near = or_(
        (row.starts_at < within.ends_at) & (row.ends_at > within.starts_at),
        (row.starts_on <= _last(within, zone)) & (row.ends_on > _first(within, zone)),
    )
    in_copy = (
        select(event.id)
        .join(CalendarRow, CalendarRow.id == event.calendar_id)
        .where(CalendarRow.external_id == row.calendar_id, event.external_id == row.event_id)
        .order_by(event.id)
        .limit(1)
        .scalar_subquery()
    )
    query = (
        select(row, event.id, event.title)
        .outerjoin(event, event.id == in_copy)
        .where(connected, near)
        .execution_options(populate_existing=True)
    )
    found = []
    for each, event_id, named in await session.execute(query):
        starts_at, ends_at = times_of(each, zone)
        of = {"event_id": event_id, "space_id": each.space_id, "space": names[each.space_id], "why": WhyOff.TIME_OFF}
        found.append(Off(**of, title=named or "", starts_at=starts_at, ends_at=ends_at))
    return found


def _holidays(holidays: Iterable[Holiday], names: Mapping[UUID, str], zone: ZoneInfo) -> list[Off]:
    return [
        Off(
            space_id=space_id,
            space=name,
            why=WhyOff.HOLIDAY,
            title=each.name,
            starts_at=comes_at(each.starts_on, None, zone),
            ends_at=comes_at(each.ends_on, None, zone),
        )
        for each in holidays
        for space_id, name in names.items()
        if is_work(name)
    ]
