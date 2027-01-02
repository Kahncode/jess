"""
The public holidays that count as days off work (features §7b, D209): those of the calendars Google shares for them.

A calendar counts unless you said otherwise, and so does each holiday of it but those you left out by name, every year.
A date you said you work is left out alone. Only the planner reads them: nothing else changes on a holiday.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.calendar_models import CalendarEventRow
from jess.db.connection_models import CalendarRow
from jess.db.time_off_models import HolidayCalendar, HolidayLeftOut, HolidayWorked

# How Google names every public holidays calendar it shares: nobody else can name one so
SHARED = "#holiday@group.v.calendar.google.com"
_DAY = timedelta(days=1)


@dataclass(frozen=True)
class Holiday:
    """`ends_on`: the day after the last one."""

    calendar_id: str
    name: str
    starts_on: date
    ends_on: date
    # What says it in Jess's copy: one event for each account that has the calendar
    event_ids: tuple[UUID, ...]


async def read_holidays(session: AsyncSession, first: date, last: date) -> list[Holiday]:
    """Those that count, on these days, without the dates you work. Once for each, whatever has it in several accounts."""
    event, calendar, out = CalendarEventRow, CalendarRow, HolidayLeftOut
    off = exists().where(HolidayCalendar.calendar_id == calendar.external_id, ~HolidayCalendar.is_on)
    left_out = exists().where(out.calendar_id == calendar.external_id, func.lower(out.name) == func.lower(event.title))
    query = (
        select(calendar.external_id, event.title, event.starts_on, event.ends_on, func.array_agg(event.id))
        .join(calendar, calendar.id == event.calendar_id)
        .where(calendar.external_id.endswith(SHARED, autoescape=True), ~off, ~left_out)
        .where(event.starts_on <= last, event.ends_on > first)
        .group_by(calendar.external_id, event.title, event.starts_on, event.ends_on)
        .order_by(event.starts_on, calendar.external_id, event.title)
    )
    rows = (await session.execute(query)).all()
    worked = set((await session.execute(select(HolidayWorked.day))).scalars()) if rows else set[date]()
    found = []
    for calendar_id, name, starts_on, ends_on, ids in rows:
        if starts_on is None or ends_on is None:
            continue  # the query has none
        found += [
            Holiday(calendar_id, name, *each, tuple(sorted(ids))) for each in _without(starts_on, ends_on, worked)
        ]
    return found


def _without(starts_on: date, ends_on: date, worked: set[date]) -> list[tuple[date, date]]:
    """Its days but those worked, each run of them together."""
    runs: dict[date, date] = {}
    first = day = starts_on
    while day < ends_on:
        if day in worked:
            first = day + _DAY
        else:
            runs[first] = day + _DAY
        day += _DAY
    return list(runs.items())
