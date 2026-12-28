"""
A change set's recorded changes: reading them, comparing them with the rows as they are now, and putting them back.

The rows are those of the tables the trigger records, found by name in `jess.db.models`, each with a one-column
primary key: the `row_id` of its changes.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import Table, bindparam, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.models import Base, Change

# Whose rows go for good, whatever is undone. What a change set wrote there is put back in those that are still there,
# and never keeps the rest from being undone: migration 0089 records who a passage is about, when two people become one
_GOES_FOR_GOOD = frozenset({"source_segments"})

type ChangeKind = Literal["added", "changed", "removed"]


@dataclass(frozen=True)
class RecordedChange:
    """One row's values before and after: `before` is None for a row added, `after` for one removed."""

    id: UUID
    change_set_id: UUID
    table_name: str
    row_id: UUID
    before: dict[str, Any] | None
    after: dict[str, Any] | None

    @property
    def kind(self) -> ChangeKind:
        if self.before is None:
            return "added"
        return "removed" if self.after is None else "changed"


@dataclass(frozen=True)
class ChangedSince:
    """
    A row a change set wrote that is no longer as it left it.

    Its listed columns `changed`, or it was `removed`, or a row the change set removed was `added` again.
    """

    table_name: str
    row_id: UUID
    state: Literal["changed", "removed", "added"]
    columns: tuple[str, ...] = ()


async def read_changes(session: AsyncSession, change_set_ids: Sequence[UUID]) -> dict[UUID, list[RecordedChange]]:
    """Each change set's changes, in the order they were first written."""
    rows = await session.execute(
        select(Change).where(Change.change_set_id.in_(change_set_ids)).order_by(Change.change_set_id, Change.id)
    )
    changes: dict[UUID, list[RecordedChange]] = defaultdict(list)
    for change in rows.scalars():
        changes[change.change_set_id].append(
            RecordedChange(
                change.id, change.change_set_id, change.table_name, change.row_id, change.before, change.after
            )
        )
    return changes


def _table(name: str) -> tuple[Table, str]:
    """The recorded table, and its primary key's column, quoted for SQL."""
    table = Base.metadata.tables[name]
    (key,) = table.primary_key.columns
    return table, key.name


def _quote(session: AsyncSession, name: str) -> str:
    return session.get_bind().dialect.identifier_preparer.quote(name)


async def _current_rows(
    session: AsyncSession, table_name: str, row_ids: list[UUID], *, lock: bool
) -> dict[UUID, dict[str, Any]]:
    _, key = _table(table_name)
    statement = (
        f"SELECT {_quote(session, key)} AS row_id, to_jsonb(t) AS row FROM {_quote(session, table_name)} t"  # noqa: S608 - names of jess.db.models, quoted
        f" WHERE {_quote(session, key)} = ANY(:ids){' FOR UPDATE' if lock else ''}"
    )
    result = await session.execute(text(statement), {"ids": row_ids})
    return {row.row_id: row.row for row in result}


def _compare(change: RecordedChange, current: dict[str, Any] | None) -> ChangedSince | None:
    if change.after is None:
        return None if current is None else ChangedSince(change.table_name, change.row_id, "added")
    if current is None:
        return ChangedSince(change.table_name, change.row_id, "removed")
    columns = tuple(name for name, value in change.after.items() if current.get(name) != value)
    return ChangedSince(change.table_name, change.row_id, "changed", columns) if columns else None


async def changed_since(
    session: AsyncSession, changes: Iterable[RecordedChange], *, lock: bool = False
) -> list[ChangedSince]:
    """
    What changed since in the rows these changes wrote: empty while every value they wrote is current (D53).

    But in the tables whose rows go for good.

    With `lock`, the rows are locked until the transaction ends, so no other write can change them before an undo.
    """
    by_table: dict[str, list[RecordedChange]] = defaultdict(list)
    for change in changes:
        if change.table_name not in _GOES_FOR_GOOD:
            by_table[change.table_name].append(change)
    found: list[ChangedSince] = []
    for table_name in sorted(by_table):
        table_changes = by_table[table_name]
        ids = sorted({change.row_id for change in table_changes})
        current = await _current_rows(session, table_name, ids, lock=lock)
        found.extend(differs for change in table_changes if (differs := _compare(change, current.get(change.row_id))))
    return found


async def restore(session: AsyncSession, change: RecordedChange) -> None:
    """Put back the row as it was before the change: remove it, add it again, or set its old values."""
    _, key = _table(change.table_name)
    table, key = _quote(session, change.table_name), _quote(session, key)
    values = bindparam("values", type_=JSONB)
    if change.before is None:
        await session.execute(text(f"DELETE FROM {table} WHERE {key} = :id"), {"id": change.row_id})  # noqa: S608
    elif change.after is None:
        statement = text(f"INSERT INTO {table} SELECT * FROM jsonb_populate_record(NULL::{table}, :values)")  # noqa: S608
        await session.execute(statement.bindparams(values), {"values": change.before})
    else:
        columns = ", ".join(_quote(session, name) for name in change.before)
        statement = text(
            f"UPDATE {table} SET ({columns}) = (SELECT {columns} FROM jsonb_populate_record(NULL::{table}, :values))"  # noqa: S608
            f" WHERE {key} = :id"
        )
        await session.execute(statement.bindparams(values), {"values": change.before, "id": change.row_id})
