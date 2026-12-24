"""
What the copy of the calendars says of a condition's event, and whether it can be relied on now.

The checks themselves are with the calendars (`jess.commands.calendars.event_checks`).
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.calendar_models import CalendarEventRow, CalendarSync
from jess.db.calendar_reads import unread
from jess.db.connection_models import CalendarRow, Connection, ConnectionRead
from jess.db.reminder_models import Condition

EVENT_ENDED = "events.ended"
EVENT_CHANGED = "events.changed"
EVENT_KINDS = frozenset({EVENT_ENDED, EVENT_CHANGED})


@dataclass(frozen=True)
class EventCopy:
    """What the copy of its calendar says of an event."""

    # None: it isn't there
    event: CalendarEventRow | None
    # False: the calendar can't be relied on now
    known: bool
    read_at: datetime | None = None
    covers_from: datetime | None = None


async def copy_of(session: AsyncSession, condition: Condition, now: datetime) -> EventCopy:
    # One statement, so the event and its calendar's last read are of one sync
    of_event = (CalendarEventRow.calendar_id == CalendarRow.id) & (CalendarEventRow.external_id == condition.event_id)
    query = (
        select(CalendarEventRow, CalendarSync.last_read_at, CalendarSync.covers_from, unread(now).label("unread"))
        .select_from(CalendarRow)
        .join(Connection, Connection.id == CalendarRow.connection_id)
        .outerjoin(ConnectionRead, ConnectionRead.connection_id == Connection.id)
        .outerjoin(CalendarSync, CalendarSync.calendar_id == CalendarRow.id)
        .outerjoin(CalendarEventRow, of_event)
        .where(Connection.account_id == condition.account_id, CalendarRow.external_id == condition.calendar_id)
        .execution_options(populate_existing=True)
    )
    row = (await session.execute(query)).one_or_none()
    if row is None:  # its account was removed, or the calendar left it
        return EventCopy(event=None, known=False)
    return EventCopy(row[0], known=not row.unread, read_at=row.last_read_at, covers_from=row.covers_from)


async def cannot_be_read(session: AsyncSession, condition: Condition, now: datetime) -> bool:
    """Whether the condition waits because its event's calendar can't be read."""
    return condition.kind in EVENT_KINDS and not (await copy_of(session, condition, now)).known
