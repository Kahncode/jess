"""The day an evening wrap is about, the same for all its parts."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc

# Work that ends past midnight wraps up the day it started
_DAY_ENDS = timedelta(hours=4)


async def wrapped_day(session: AsyncSession, now: datetime) -> tuple[date, ZoneInfo]:
    """With your time zone."""
    zone = await zone_or_utc(session)
    return (now.astimezone(zone) - _DAY_ENDS).date(), zone
