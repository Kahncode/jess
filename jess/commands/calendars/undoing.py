"""
Undoing a change set that wrote in your calendars (tech §2.7): its events are put back with its rows, or nothing is.

An event that changed since, at the provider or by Jess, refuses the undo: each write kept the version it left. One that
a run's turn wrote several times is put back once, as it was before the first; or, when you changed it between two of
them, as you left it.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.auto_reply import recording as auto_reply
from jess.commands.calendars import journal
from jess.commands.calendars.writes import CalendarWriteFailedError, EventWrite, Reason
from jess.commands.calendars.writing import carry_out, hold_syncs
from jess.commands.changes import ChangedSince
from jess.commands.layer import Actor
from jess.commands.mail.moves import moved_by, put_back
from jess.commands.secrets.client import SecretsClient
from jess.commands.undo import ChangedSinceError, check_undo, lock_undo, undo
from jess.db.calendar_write_models import CalendarWrite


@dataclass(frozen=True)
class _Written:
    """What a change set made of one event: from before its `first` write to after its `last`."""

    first: CalendarWrite
    last: CalendarWrite

    @property
    def stays(self) -> bool:
        """Added and deleted again: there is nothing to put back."""
        return self.first.before is None and self.last.after is None


def _by_event(rows: Sequence[CalendarWrite]) -> list[_Written]:
    found: dict[tuple[str, str], _Written] = {}
    for row in rows:
        key = row.calendar_id, row.event_id
        was = found.pop(key, None)
        # One the change set added goes, whatever you made of it meanwhile, as its block does
        follows = was is not None and (was.first.before is None or was.last.etag_after == row.etag_before)
        found[key] = _Written(was.first if was is not None and follows else row, row)
    return [each for each in found.values() if not each.stays]


async def undo_change_set(
    session: AsyncSession, client: SecretsClient, change_set_id: UUID, *, actor: Actor, now: datetime
) -> UUID:
    """
    Undo a change set, with its events, the emails it moved and the automatic reply it set, and return the undo's.

    For whatever undoes on your word.
    """
    # The events of what a finished task freed are written after its change set (`jess.commands.planning.freeing`)
    await lock_undo(session, change_set_id)
    if moves := await moved_by(session, change_set_id):
        await check_undo(session, change_set_id)
        for move in moves:
            await put_back(session, client, move)
    if replies := await auto_reply.replies_of(session, change_set_id):
        await check_undo(session, change_set_id)
        for reply in replies:
            await auto_reply.put_back(session, client, reply)
    rows = await journal.written_by(session, change_set_id)
    written = _by_event(rows)
    if not written:
        return await undo(session, change_set_id, actor=actor, events_put_back=True)
    await hold_syncs(session, {row.account_id for row in rows})
    # Refused before the provider hears of it. The rows stay locked until the end
    await check_undo(session, change_set_id)

    async def finish() -> tuple[UUID, UUID]:
        undone = await undo(session, change_set_id, actor=actor, events_put_back=True)
        return undone, undone

    try:
        undone = await carry_out(session, client, [_back(each) for each in reversed(written)], finish, now)
    except CalendarWriteFailedError as error:
        changed = next((each.last for each in written if each.last.event_id == error.event_id), None)
        if error.reason is Reason.CHANGED and changed is not None and not error.left:
            state = "changed" if changed.after is not None else "added"
            raise ChangedSinceError([ChangedSince("calendar_writes", changed.id, state)]) from error
        raise
    await _versions_follow(session, [each.first for each in written], undone)
    return undone


def _back(written: _Written) -> EventWrite:
    was, last = journal.noted(written.first), written.last
    return EventWrite(was.calendar, was.event_id, was.before, etag=last.etag_after, brings_back=last.after is None)


async def _versions_follow(session: AsyncSession, rows: Sequence[CalendarWrite], undone: UUID) -> None:
    """
    An event put back says what the write before left, under a new version: that write can then be undone in its turn.

    As rows can: an older change set is undone once every value it wrote is current again (D53).
    """
    now = {(row.calendar_id, row.event_id): row.etag_after for row in await journal.written_by(session, undone)}
    for row in rows:
        etag = now[row.calendar_id, row.event_id]
        await journal.version_follows(session, row.calendar_id, row.event_id, row.etag_before, etag)
