"""
Activity (features §9, tech §2.7): change sets newest first, paged, filtered and searched.

Each entry says whether it can be undone, and when it can't because something it wrote changed since, what changed.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.changes import ChangedSince, RecordedChange, changed_since, read_changes
from jess.commands.layer import Actor
from jess.db.models import ChangeSet

type UndoState = Literal["available", "changed_since", "undone", "not_undoable"]


@dataclass(frozen=True)
class ActivityFilter:
    actor: Actor | None = None
    space_id: UUID | None = None
    # True: only failures; False: no failures; None: both
    failed: bool | None = None
    search: str | None = None


@dataclass(frozen=True)
class Entry:
    id: UUID
    created_at: datetime
    actor: Actor
    summary: str
    space_id: UUID | None
    failure: str | None
    undoes: UUID | None
    changes: list[RecordedChange]
    undo: UndoState
    changed_since: list[ChangedSince]


@dataclass(frozen=True)
class Page:
    entries: list[Entry]
    # The `before` of the next page, None on the last one
    next_before: UUID | None


def _like(search: str) -> str:
    escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _query(where: ActivityFilter, before: UUID | None, limit: int) -> Select[ChangeSet]:
    # Ids are UUIDv7: newest first is the ids' order
    query = select(ChangeSet).order_by(ChangeSet.id.desc()).limit(limit + 1)
    if before is not None:
        query = query.where(ChangeSet.id < before)
    if where.actor is not None:
        query = query.where(ChangeSet.actor == where.actor.value)
    if where.space_id is not None:
        query = query.where(ChangeSet.space_id == where.space_id)
    if where.failed is not None:
        query = query.where(ChangeSet.failure.is_not(None) if where.failed else ChangeSet.failure.is_(None))
    if where.search:
        pattern = _like(where.search)
        query = query.where(
            or_(ChangeSet.summary.ilike(pattern, escape="\\"), ChangeSet.failure.ilike(pattern, escape="\\"))
        )
    return query


async def _undone(session: AsyncSession, ids: Sequence[UUID]) -> set[UUID]:
    rows = await session.execute(select(ChangeSet.undoes).where(ChangeSet.undoes.in_(ids)))
    return {undone for undone in rows.scalars() if undone is not None}


async def _entry(session: AsyncSession, change_set: ChangeSet, changes: list[RecordedChange], *, undone: bool) -> Entry:
    since: list[ChangedSince] = []
    state: UndoState
    if change_set.undoes is not None or change_set.failure is not None or not changes:
        state = "not_undoable"
    elif undone:
        state = "undone"
    else:
        since = await changed_since(session, changes)
        state = "changed_since" if since else "available"
    return Entry(
        id=change_set.id,
        created_at=change_set.created_at,
        actor=Actor(change_set.actor),
        summary=change_set.summary,
        space_id=change_set.space_id,
        failure=change_set.failure,
        undoes=change_set.undoes,
        changes=changes,
        undo=state,
        changed_since=since,
    )


async def read_activity(
    session: AsyncSession, where: ActivityFilter, *, before: UUID | None = None, limit: int = 50
) -> Page:
    """One page of Activity, newest first, from the entry before `before` (None: the newest)."""
    rows = list((await session.execute(_query(where, before, limit))).scalars())
    page, more = rows[:limit], len(rows) > limit
    ids = [change_set.id for change_set in page]
    changes = await read_changes(session, ids)
    undone = await _undone(session, ids)
    entries = [await _entry(session, cs, changes.get(cs.id, []), undone=cs.id in undone) for cs in page]
    return Page(entries=entries, next_before=page[-1].id if more else None)
