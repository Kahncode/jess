"""
Undo (tech §2.7, D53): a change set is undone only while every value it wrote is still the current one.

Undo puts all the old values back, as a new change set naming the one it undid, or changes nothing. It holds a lock on
the change set, so two undos of it apply once, and locks the rows it compares, so no write changes them in between.
An undo, and a recorded failure, can't be undone: there is no redo.
"""

from typing import Any
from uuid import UUID

from sqlalchemy import exists, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.changes import ChangedSince, changed_since, read_changes, restore
from jess.commands.layer import Actor, ChangeSetRow, CommandError, NotFoundError, recording
from jess.db.models import ChangeSet

# The tables whose rows make the shape of the items, parents and `blocks` links, under the user's tree lock
TREE_TABLES = frozenset({"items", "item_links"})


class ChangeSetNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such change in Activity")


class NotUndoableError(CommandError):
    code = "not_undoable"

    def __init__(self) -> None:
        super().__init__("This can't be undone: it is an undo or a failure, and changed nothing")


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


async def _lock(session: AsyncSession, change_set_id: UUID) -> None:
    # Until the transaction ends: a second undo of the same change set waits, then finds it undone
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"undo:{change_set_id}"}
    )


async def undo(session: AsyncSession, change_set_id: UUID, *, actor: Actor) -> UUID:
    """Undo a change set as a whole, in the session's transaction, and return the undo's change set."""
    await _lock(session, change_set_id)
    original = (await session.execute(select(ChangeSet).where(ChangeSet.id == change_set_id))).scalar_one_or_none()
    if original is None:
        raise ChangeSetNotFoundError
    if original.undoes is not None or original.failure is not None:
        raise NotUndoableError
    if (await session.execute(select(exists().where(ChangeSet.undoes == change_set_id)))).scalar_one():
        raise AlreadyUndoneError
    changes = (await read_changes(session, [change_set_id])).get(change_set_id, [])
    if any(change.table_name in TREE_TABLES for change in changes):
        # Before the rows: the parent and `blocks` loop checks take this lock too, so taken after the rows it would wait
        # in the reverse order of a command changing the tree, and deadlock with it
        await session.execute(text("SELECT jess_lock_item_tree()"))
    if changed := await changed_since(session, changes, lock=True):
        raise ChangedSinceError(changed)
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
    except IntegrityError as error:
        raise ConflictsError from error
    return row.id
