"""
The change marker of the routines that read calendars (tech §3.1): unchanged since a run that worked, the next is skipped.

A calendar whose last read failed, or is too old (the worker was stopped, say), can't tell: the routine then runs.
"""

from collections.abc import Awaitable, Callable, Collection
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.runs.registry import Source
from jess.commands.series import clock
from jess.db.calendar_models import CalendarSync
from jess.db.calendar_reads import unread
from jess.db.connection_models import CalendarRow, Connection, ConnectionRead

# The calendars a routine reads, by their ids now
type Reads = Callable[[AsyncSession], Awaitable[Collection[UUID]]]


async def changes_marker(session: AsyncSession, calendars: Collection[UUID] | None = None) -> str | None:
    """
    A value that changes when an event of these calendars does, or of all of them (None).

    None when it can't tell: one of them can't be read now, or there is none. The sync token isn't used: Google may
    give another one with nothing changed, and each night's whole read brings a new one.
    """
    query = (
        select(CalendarRow.id, CalendarSync.changes, unread(clock.now()).label("unread"))
        .select_from(Connection)
        # An account whose list was never read has none: it can't tell either
        .outerjoin(CalendarRow, CalendarRow.connection_id == Connection.id)
        .outerjoin(ConnectionRead, ConnectionRead.connection_id == Connection.id)
        .outerjoin(CalendarSync, CalendarSync.calendar_id == CalendarRow.id)
        .where(Connection.account_id.is_not(None))
        .order_by(CalendarRow.id)
    )
    if calendars is not None:
        query = query.where(CalendarRow.id.in_(calendars))
    rows = (await session.execute(query)).all()
    missing = calendars is not None and len(rows) != len(set(calendars))
    if not rows or missing or any(row.unread for row in rows):
        return None
    return " ".join(f"{row.id}:{row.changes}" for row in rows)


def calendar_changes(reads: Reads | None = None) -> Source:
    """What a routine that reads calendars declares in its `sources`: those `reads` names, or all of them."""

    async def marker(session: AsyncSession) -> str | None:
        return await changes_marker(session, None if reads is None else await reads(session))

    return Source(name="calendars", marker=marker)
