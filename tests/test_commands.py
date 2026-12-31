"""The command layer: every command recorded and undone as a whole (D53), and the change sets the trigger records."""

import asyncio
import uuid
from typing import Any, LiteralString
from uuid import UUID

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import COMMANDS, Actor, execute, undo
from jess.commands.changes import ChangedSince, RecordedChange, read_changes
from jess.commands.layer import ChangeSetRow, recording
from jess.commands.spaces import CreateSpace, RenameSpace, SpaceNameTakenError
from jess.commands.undo import AlreadyUndoneError, ChangedSinceError, NotUndoableError
from jess.db.database import Database
from jess.db.models import ChangeSet

# With the devices, and whether they take notifications: commands write them, but nothing records them, as none can be brought back.
# And the pieces of imports, of which only what was decided is recorded, and the hashes of agents' keys, for the same reason as devices
WRITTEN_TABLES: LiteralString = """
    SELECT c.relname::text FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
    WHERE t.tgname = 'record_change' UNION SELECT 'push_subscriptions' UNION SELECT 'sessions'
    UNION SELECT 'import_pieces' UNION SELECT 'import_parts' UNION SELECT 'agent_tokens' ORDER BY 1
"""


async def snapshot(session: AsyncSession) -> dict[str, Any]:
    """Every row commands write, and how many change sets there are."""
    tables = (await session.execute(text(WRITTEN_TABLES))).scalars().all()
    # In one query: this runs for each command, three times over
    held = " UNION ALL ".join(f"SELECT '{table}', to_jsonb(t)::text FROM {table} t" for table in tables)  # noqa: S608
    rows: dict[str, Any] = {table: [] for table in tables}
    for table, row in sorted((await session.execute(text(held))).all()):
        rows[table].append(row)
    rows["change_sets"] = (await session.execute(select(func.count()).select_from(ChangeSet))).scalar_one()
    return rows


def rows(state: dict[str, Any]) -> dict[str, Any]:
    return {table: rows for table, rows in state.items() if table != "change_sets"}


@pytest.mark.parametrize("name", sorted(COMMANDS))
async def test_every_command_is_recorded_then_undone_to_the_start(database: Database, user_id: UUID, name: str) -> None:
    async with database.transaction(user_id=user_id) as session:
        command = await COMMANDS[name].example(session)
        start = await snapshot(session)

        actor = Actor.YOU if COMMANDS[name].only_yours else Actor.JESS
        done = await execute(session, command, actor=actor)
        assert done.change_set_id is not None
        assert rows(await snapshot(session)) != rows(start)

        if COMMANDS[name].final:
            with pytest.raises(NotUndoableError):
                await undo(session, done.change_set_id, actor=Actor.YOU)
            return
        await undo(session, done.change_set_id, actor=Actor.YOU)
        assert rows(await snapshot(session)) == rows(start)


async def test_undo_is_refused_and_changes_nothing_once_a_value_changed_since(
    database: Database, user_id: UUID
) -> None:
    async with database.transaction(user_id=user_id) as session:
        created = await execute(session, CreateSpace(name="Work"), actor=Actor.JESS)
        await execute(session, RenameSpace(space_id=created.value.id, name="Office"), actor=Actor.YOU)
        before = await snapshot(session)

        assert created.change_set_id is not None
        with pytest.raises(ChangedSinceError) as refused:
            await undo(session, created.change_set_id, actor=Actor.YOU)

        assert refused.value.changed == [ChangedSince("spaces", created.value.id, "changed", ("name",))]
        assert await snapshot(session) == before


async def test_two_undos_at_the_same_moment_apply_once(database: Database, user_id: UUID) -> None:
    async with database.transaction(user_id=user_id) as session:
        created = await execute(session, CreateSpace(name="Work"), actor=Actor.YOU)
    assert created.change_set_id is not None
    change_set_id = created.change_set_id

    async def attempt() -> str:
        try:
            async with database.transaction(user_id=user_id) as session:
                await undo(session, change_set_id, actor=Actor.YOU)
        except AlreadyUndoneError:
            return "refused"
        return "undone"

    assert sorted(await asyncio.gather(attempt(), attempt())) == ["refused", "undone"]
    async with database.transaction(user_id=user_id) as session:
        undos = await session.execute(select(func.count()).where(ChangeSet.undoes == change_set_id))
        assert undos.scalar_one() == 1


async def test_a_refused_command_leaves_nothing_and_ends_its_change_set(database: Database, user_id: UUID) -> None:
    async with database.transaction(user_id=user_id) as session:
        await execute(session, CreateSpace(name="Work"), actor=Actor.YOU)
        before = await snapshot(session)

        with pytest.raises(SpaceNameTakenError):
            await execute(session, CreateSpace(name="work"), actor=Actor.YOU)

        assert await snapshot(session) == before
        assert (await session.execute(text("SELECT current_setting('jess.change_set_id', true)"))).scalar() in {
            None,
            "",
        }


RENAME = "UPDATE spaces SET name = :name WHERE id = :id"
ADD = "INSERT INTO spaces (id, user_id, name) VALUES (:id, jess_user_id(), :name)"
REMOVE = "DELETE FROM spaces WHERE id = :id"


def _names(change: RecordedChange) -> tuple[str, str | None, str | None]:
    return change.kind, (change.before or {}).get("name"), (change.after or {}).get("name")


# Several writes to one row in a change set make one change, from the row before the change set to the row after it.
# The row is the space "Work", or a new one
@pytest.mark.parametrize(
    ("new", "writes", "recorded"),
    [
        (False, [(RENAME, "Office"), (RENAME, "Desk")], [("changed", "Work", "Desk")]),
        (False, [(RENAME, "Office"), (RENAME, "Work")], []),
        (False, [(RENAME, "Office"), (REMOVE, None)], [("removed", "Work", None)]),
        (False, [(REMOVE, None), (ADD, "Office")], [("changed", "Work", "Office")]),
        (False, [(REMOVE, None), (ADD, "Work")], []),
        (True, [(ADD, "Home"), (RENAME, "House")], [("added", None, "House")]),
        (True, [(ADD, "Home"), (RENAME, "House"), (REMOVE, None)], []),
    ],
)
async def test_writes_to_one_row_merge_into_one_change(
    database: Database, user_id: UUID, *, new: bool, writes: list[tuple[str, str | None]], recorded: list[tuple]
) -> None:
    async with database.transaction(user_id=user_id) as session:
        work = (await execute(session, CreateSpace(name="Work"), actor=Actor.YOU)).value.id
        start = await snapshot(session)
        row_id = uuid.uuid7() if new else work

        async with recording(session, ChangeSetRow(actor=Actor.YOU, summary="Writes")) as change_set:
            for statement, name in writes:
                await session.execute(text(statement), {"id": row_id, "name": name})

        changes = (await read_changes(session, [change_set.id])).get(change_set.id, [])
        assert [_names(change) for change in changes] == recorded
        assert change_set.recorded == bool(recorded)
        if change_set.recorded:
            await undo(session, change_set.id, actor=Actor.YOU)
            assert rows(await snapshot(session)) == rows(start)
