"""
What moves when your time zone does (tech §3.10), at the end of every change set that wrote a trip or your settings.

The open occurrences of series that follow you, still to come, get the moment their local time has where you will be.
Each stays the same row, of the same day and time, so none is asked twice and none is lost; one that came already stays.
The wakes of your routines follow beside it (`jess.commands.routines.following`), and those of your reminders in the
database (`jess_reminder_moment`).
"""

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.followers import follow_tables
from jess.commands.series import clock
from jess.commands.series.engine import OccurrenceStatus, ZoneMode
from jess.commands.series.rules import comes_at
from jess.commands.zones import NoTimeZoneError, current_zone
from jess.db.series_models import Occurrence, Series


async def move_occurrences(session: AsyncSession) -> None:
    try:
        zone = await current_zone(session)
    except NoTimeZoneError:
        return
    row = Occurrence
    query = select(row.id, row.due_on, row.due_time, row.due_at).join(Series, Series.id == row.series_id)
    query = query.where(Series.stopped_at.is_(None), Series.zone_mode == ZoneMode.FOLLOWS_ME)
    query = query.where(row.status == OccurrenceStatus.OPEN, row.due_at > clock.now()).order_by(row.id)
    for occurrence_id, day, at, was in (await session.execute(query)).all():
        if (due_at := comes_at(day, at, zone)) != was:
            await session.execute(update(row).where(row.id == occurrence_id).values(due_at=due_at))


follow_tables({"trips", "settings"}, move_occurrences)
