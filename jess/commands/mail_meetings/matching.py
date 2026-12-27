"""The event that is in your calendars already for a meeting agreed by email (features §14)."""

from collections.abc import Collection
from datetime import date, datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, Text, any_, func, literal, or_, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import touches
from jess.db.calendar_models import CalendarEventRow
from jess.db.connection_models import CalendarRow
from jess.providers.calendars import Role
from jess.providers.events import Period, Reply


async def event_for(
    session: AsyncSession, people: Collection[str], *, starts_at: datetime, ends_at: datetime
) -> UUID | None:
    """
    One with any of them at that time, or one of yours that starts then and names no guest, as you wrote it down.

    An invitation you declined isn't one, nor a block of Jess's.
    """
    event = CalendarEventRow
    during = (event.starts_at < ends_at) & (event.ends_at > starts_at)
    noted = (event.starts_at == starts_at) & (func.cardinality(event.guests) == 0) & event.author.is_not(None)
    return await _first(session, or_(during & _with(people), noted & event.busy))


async def event_on(session: AsyncSession, people: Collection[str], day: date, zone: ZoneInfo) -> UUID | None:
    """One with any of them that day, when the emails leave the time unclear."""
    first = datetime.combine(day, datetime.min.time(), zone)
    period = Period(
        starts_at=first, ends_at=datetime.combine(date.fromordinal(day.toordinal() + 1), first.time(), zone)
    )
    at_times = CalendarEventRow.starts_at.is_not(None)
    return await _first(session, at_times & touches(period, zone) & _with(people))


def _with(people: Collection[str]) -> ColumnElement[bool]:
    event, whom = CalendarEventRow, literal(sorted(people), ARRAY(Text))
    return or_(event.guests.op("&&")(whom), event.author == any_(whom))


async def _first(session: AsyncSession, is_it: ColumnElement[bool]) -> UUID | None:
    event = CalendarEventRow
    query = (
        select(event.id)
        .join(CalendarRow, CalendarRow.id == event.calendar_id)
        .where(CalendarRow.role == Role.OWNER, ~event.made_by_jess, event.reply.is_distinct_from(Reply.DECLINED))
        .where(is_it)
        .limit(1)
    )
    return (await session.execute(query)).scalar_one_or_none()
