"""
Undo (tech §2.7, D53): a change set is undone only while every value it wrote is still the current one.

Undo puts all the old values back, as a new change set naming the one it undid, or changes nothing. It holds a lock on
the change set, so two undos of it apply once, and locks the rows it compares, so no write changes them in between.
An undo, and a recorded failure, can't be undone: there is no redo.
"""

from typing import Any
from uuid import UUID

from sqlalchemy import exists, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.recorded import put_back, settle, wrote_pages
from jess.commands.changes import ChangedSince, RecordedChange, changed_since, read_changes, restore
from jess.commands.layer import COMMANDS, Actor, ChangeSetRow, CommandError, NotFoundError, recording
from jess.commands.library import recorded as library
from jess.commands.project_files import rows as project_files
from jess.commands.skills import recorded as skills
from jess.commands.skills.shipping import stays_undone
from jess.commands.writing import kept as writing
from jess.db.calendar_write_models import CalendarWrite
from jess.db.models import ChangeSet, Run

# The tables whose rows make the shape of the items, parents and `blocks` links, under the user's tree lock
TREE_TABLES = frozenset({"items", "item_links"})


class ChangeSetNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such change in Activity")


class NotUndoableError(CommandError):
    code = "not_undoable"

    def __init__(self) -> None:
        super().__init__("This can't be undone: it is an undo, a failure, or the record of something done outside Jess")


class StillWorkingError(CommandError):
    """The run it comes from isn't finished: it would go on writing to what was undone."""

    code = "still_working"

    def __init__(self) -> None:
        super().__init__("I'm still working on this: stop me first, then undo it")


class AlreadyUndoneError(CommandError):
    code = "already_undone"

    def __init__(self) -> None:
        super().__init__("This was undone already")


class ConflictsError(CommandError):
    """The database refused the old values: something written since depends on them, or took their place."""

    code = "conflicts"

    def __init__(self) -> None:
        super().__init__("This can't be undone: something done since depends on it")


class ChangedSinceError(CommandError):
    """Something it wrote has changed since: nothing was undone. `changed` names what."""

    code = "changed_since"

    def __init__(self, changed: list[ChangedSince]) -> None:
        super().__init__("Changed since, so it can't be undone as a whole")
        self.changed = changed

    def details(self) -> dict[str, Any]:
        return {
            "changed_since": [
                {"table": c.table_name, "row_id": str(c.row_id), "state": c.state, "columns": list(c.columns)}
                for c in self.changed
            ]
        }


def is_final(command: str | None) -> bool:
    """Whether it records something done outside Jess (`Command.final`)."""
    return command is not None and command in COMMANDS and COMMANDS[command].final


async def lock_undo(session: AsyncSession, change_set_id: UUID) -> None:
    # Until the transaction ends: a second undo of the same change set waits, then finds it undone
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"undo:{change_set_id}"}
    )


class WroteEventsError(CommandError):
    """It wrote in a calendar, which this undo doesn't reach (`jess.commands.calendars.undoing` does)."""

    code = "wrote_events"

    def __init__(self) -> None:
        super().__init__("This wrote in your calendar: its events are to be put back with it")


async def check_undo(session: AsyncSession, change_set_id: UUID) -> tuple[ChangeSet, list[RecordedChange]]:
    """The change set and its changes, if it may be undone now. Its rows stay locked until the transaction ends."""
    await lock_undo(session, change_set_id)
    original = (await session.execute(select(ChangeSet).where(ChangeSet.id == change_set_id))).scalar_one_or_none()
    if original is None:
        raise ChangeSetNotFoundError
    if original.undoes is not None or original.failure is not None or is_final(original.command):
        raise NotUndoableError
    working = exists().where(
        Run.change_set_id == change_set_id, Run.status == "running", Run.lease_expires_at > func.clock_timestamp()
    )
    if (await session.execute(select(working))).scalar_one():
        raise StillWorkingError
    if (await session.execute(select(exists().where(ChangeSet.undoes == change_set_id)))).scalar_one():
        raise AlreadyUndoneError
    changes = (await read_changes(session, [change_set_id])).get(change_set_id, [])
    if any(change.table_name in TREE_TABLES for change in changes):
        # Before the rows: the parent and `blocks` loop checks take this lock too, so taken after the rows it would wait
        # in the reverse order of a command changing the tree, and deadlock with it
        await session.execute(text("SELECT jess_lock_item_tree()"))
    await _settle_files(session, changes)
    if changed := await changed_since(session, changes, lock=True):
        raise ChangedSinceError(changed)
    return original, changes


async def _settle_files(session: AsyncSession, changes: list[RecordedChange]) -> None:
    """What you changed by hand since in the files it wrote counts as changed since."""
    if wrote_pages(changes):
        await settle(session)
    for kept in (writing, library, skills):
        if kept.wrote(changes):
            await kept.settle(session)
    await project_files.settle_changed(session, changes)


async def _put_files_back(session: AsyncSession, changes: list[RecordedChange], summary: str) -> None:
    if wrote_pages(changes):
        await put_back(session, changes, summary)
    if writing.wrote(changes):
        await writing.put_back(session, summary)
    for kept in (library, skills, project_files):
        if kept.wrote(changes):
            await kept.put_back(session, changes, summary)


async def undo(session: AsyncSession, change_set_id: UUID, *, actor: Actor, events_put_back: bool = False) -> UUID:
    """
    Undo a change set as a whole, in the session's transaction, and return the undo's change set.

    One that wrote in a calendar is refused, unless the caller put its events back (`events_put_back`).
    """
    original, changes = await check_undo(session, change_set_id)
    wrote = select(exists().where(CalendarWrite.change_set_id == change_set_id))
    if not events_put_back and (await session.execute(wrote)).scalar_one():
        raise WroteEventsError
    row = ChangeSetRow(
        actor=actor,
        summary=f"Undid: {original.summary}",
        command=original.command,
        space_id=original.space_id,
        undoes=change_set_id,
    )
    try:
        async with recording(session, row):
            # Newest first, so a row is removed before the one it depends on
            for change in reversed(changes):
                await restore(session, change)
            await _put_files_back(session, changes, row.summary)
            if original.actor == Actor.SYSTEM:
                await stays_undone(session, changes)
    except IntegrityError as error:
        raise ConflictsError from error
    if actor is Actor.YOU:
        from jess.commands.looking_back.quiet import after_undo  # noqa: PLC0415 - it queues runs

        await after_undo(session, change_set_id)
    return row.id
