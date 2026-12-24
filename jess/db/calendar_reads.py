"""Whether what was last read of a calendar can still be relied on, for whatever reads its copy without a sync."""

from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, func, or_

from jess.db.calendar_models import CalendarSync
from jess.db.connection_models import Connection, ConnectionRead

# Older than this, a read is no longer how the calendar is: an account that works is read every 90 seconds
FRESH = timedelta(minutes=5)


def unread(now: datetime) -> ColumnElement[bool]:
    """In SQL, over a calendar outer joined to its account's and its own last read: it can't be relied on now."""
    problem = func.coalesce(Connection.problem, ConnectionRead.problem, CalendarSync.problem)
    read_at = CalendarSync.last_read_at
    return or_(problem.is_not(None), read_at.is_(None), read_at < now - FRESH)
