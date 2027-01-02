"""
The ordinary events that may be time off (tech §3.11), where Google has no kind for it: picked by code alone.

Your own, on a calendar of yours in a personal account, for a whole day or more, once, and not a birthday. One someone
else may have written is never among them, so no other person's words reach the model or the card.
"""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import ColumnElement, and_, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.db.calendar_models import CalendarEventRow
from jess.db.calendar_write_models import JessCalendarRow
from jess.db.connection_models import CalendarRow, Connection
from jess.db.time_off_models import TimeOff, TimeOffLook
from jess.providers.calendars import Role
from jess.providers.events import EventKind

_DAY = timedelta(days=1)


async def may_be_time_off(
    session: AsyncSession, now: datetime, look: TimeOffLook | None = None
) -> list[tuple[CalendarEventRow, str, UUID]]:
    """Those to come or under way, the earliest first, each with its calendar and space; `look`: its event alone."""
    row, calendar = CalendarEventRow, CalendarRow
    today = now.astimezone(await zone_or_utc(session)).date()
    tied = exists().where(TimeOff.calendar_id == calendar.external_id, TimeOff.event_id == row.external_id)
    of_jess = exists().where(JessCalendarRow.external_id == calendar.external_id)
    wanted: list[ColumnElement[bool]] = [
        Connection.kind == "personal",
        calendar.role == Role.OWNER,
        row.kind == EventKind.NORMAL,
        ~row.untrusted,
        ~row.made_by_jess,
        row.series_id.is_(None),
        or_(row.ends_on > today, and_(row.ends_at > now, row.ends_at - row.starts_at >= _DAY)),
        ~tied,
        ~of_jess,
    ]
    if look is not None:
        wanted += [calendar.external_id == look.calendar_id, row.external_id == look.event_id]
    query = (
        select(row, calendar.external_id, Connection.space_id)
        .join(calendar, calendar.id == row.calendar_id)
        .join(Connection, Connection.id == calendar.connection_id)
        .where(*wanted)
        .order_by(row.starts_on, row.starts_at, row.id)
        .execution_options(populate_existing=True)
    )
    found = {
        (calendar_id, event.external_id): (event, calendar_id, space_id)
        for event, calendar_id, space_id in await session.execute(query)
    }
    return list(found.values())
