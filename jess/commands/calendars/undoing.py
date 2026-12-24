"""
Undoing a change set that wrote in your calendars (tech §2.7): its events are put back with its rows, or nothing is.

An event that changed since, at the provider or by Jess, refuses the undo: each write kept the version it left.
"""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars import journal
from jess.commands.calendars.writes import CalendarWriteFailedError, EventWrite, Reason
from jess.commands.calendars.writing import carry_out
from jess.commands.changes import ChangedSince
from jess.commands.layer import Actor
from jess.commands.secrets.client import SecretsClient
from jess.commands.undo import ChangedSinceError, check_undo, undo
from jess.db.calendar_write_models import CalendarWrite


async def undo_change_set(
    session: AsyncSession, client: SecretsClient, change_set_id: UUID, *, actor: Actor, now: datetime
) -> UUID:
    """Undo a change set, its events included, and return the undo's. For whatever undoes on your word."""
    rows = await journal.written_by(session, change_set_id)
    if not rows:
        return await undo(session, change_set_id, actor=actor)
    # Refused before the provider hears of it. The rows stay locked until the end
    await check_undo(session, change_set_id)

    async def finish() -> tuple[UUID, UUID]:
        undone = await undo(session, change_set_id, actor=actor, events_put_back=True)
        return undone, undone

    try:
        undone = await carry_out(session, client, [_back(row) for row in reversed(rows)], finish, now)
    except CalendarWriteFailedError as error:
        changed = next((row for row in rows if row.event_id == error.event_id), None)
        if error.reason is Reason.CHANGED and changed is not None and not error.left:
            state = "changed" if changed.after is not None else "added"
            raise ChangedSinceError([ChangedSince("calendar_writes", changed.id, state)]) from error
        raise
    await _versions_follow(session, rows, undone)
    return undone


def _back(row: CalendarWrite) -> EventWrite:
    was = journal.noted(row)
    return EventWrite(was.calendar, was.event_id, was.before, etag=row.etag_after, brings_back=was.after is None)


async def _versions_follow(session: AsyncSession, rows: Sequence[CalendarWrite], undone: UUID) -> None:
    """
    An event put back says what the write before left, under a new version: that write can then be undone in its turn.

    As rows can: an older change set is undone once every value it wrote is current again (D53).
    """
    now = {(row.calendar_id, row.event_id): row.etag_after for row in await journal.written_by(session, undone)}
    for row in rows:
        etag = now[row.calendar_id, row.event_id]
        if etag is not None and row.etag_before is not None:
            same = (CalendarWrite.calendar_id == row.calendar_id) & (CalendarWrite.event_id == row.event_id)
            earlier = update(CalendarWrite).where(same, CalendarWrite.etag_after == row.etag_before)
            await session.execute(earlier.values(etag_after=etag))
