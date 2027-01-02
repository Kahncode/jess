"""The day an evening wrap is about, the same for all its parts."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import starts
from jess.commands.scheduling.spans import Span
from jess.commands.zones import zone_or_utc

# Work that ends past midnight wraps up the day it started
_DAY_ENDS = timedelta(hours=4)


async def wrapped_day(session: AsyncSession, now: datetime) -> tuple[date, ZoneInfo]:
    """With your time zone."""
    zone = await zone_or_utc(session)
    return (now.astimezone(zone) - _DAY_ENDS).date(), zone


async def wrapped_span(session: AsyncSession, now: datetime) -> tuple[date, Span]:
    """With all of its time until now."""
    day, zone = await wrapped_day(session, now)
    return day, Span(starts(day, zone), max(now, starts(day + timedelta(days=1), zone)))
