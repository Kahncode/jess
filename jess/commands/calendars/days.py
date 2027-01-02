"""Whole days as times, in your time zone: a day may last 23 or 25 hours there."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.series.engine import NoTimeZoneError, home_zone
from jess.db.calendar_models import CalendarEventRow
from jess.db.time_off_models import TimeOff
from jess.providers.events import Period


async def zone_or_utc(session: AsyncSession) -> ZoneInfo:
    """For what doesn't decide anything: your busy time is refused without a time zone."""
    try:
        return await home_zone(session)
    except NoTimeZoneError:
        return ZoneInfo("UTC")


def starts(day: date, zone: ZoneInfo) -> datetime:
    """The first moment of a day there, also when its midnight is skipped by a clock change."""
    return datetime.combine(day, time(), zone).astimezone(UTC)


def times_of(event: CalendarEventRow | TimeOff, zone: ZoneInfo) -> tuple[datetime, datetime]:
    """From when to when an event lasts, its whole days as they are in this zone."""
    if event.starts_on is not None and event.ends_on is not None:
        return starts(event.starts_on, zone), starts(event.ends_on, zone)
    if event.starts_at is None or event.ends_at is None:
        msg = "An event has neither days nor times"
        raise ValueError(msg)
    return event.starts_at, event.ends_at


def touches(period: Period, zone: ZoneInfo) -> ColumnElement[bool]:
    """The events with a moment in the period, one without length included."""
    first = period.starts_at.astimezone(zone).date()
    last = (period.ends_at - timedelta(microseconds=1)).astimezone(zone).date()
    row = CalendarEventRow
    at_times = and_(
        row.starts_at < period.ends_at, or_(row.ends_at > period.starts_at, row.starts_at >= period.starts_at)
    )
    return or_(at_times, and_(row.starts_on <= last, row.ends_on > first))
