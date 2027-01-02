"""
Activity (features §9, tech §2.7): change sets newest first, paged, filtered and searched.

Each entry says whether it can be undone, and when it can't because something it wrote changed since, what changed.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.activity_why import WhyCould, why_of
from jess.commands.agent_keys.views import names_of
from jess.commands.changes import ChangedSince, RecordedChange, changed_since, read_changes
from jess.commands.layer import Actor
from jess.commands.library.own_changes import OwnChange, own_changes_in
from jess.commands.notifications.read import NotificationView, notified_in
from jess.commands.undo import is_final
from jess.db.models import Base, ChangeSet, EffectRow

# The column that names a row, in the tables that have one
_NAME_COLUMNS = {"items": "title", "spaces": "name", "labels": "name", "measures": "name", "brain_pages": "path"}

type UndoState = Literal["available", "changed_since", "undone", "not_undoable"]


@dataclass(frozen=True)
class ActivityFilter:
    # Any of these actors; None: every one
    actors: frozenset[Actor] | None = None
    space_id: UUID | None = None
    # True: only failures; False: no failures; None: both
    failed: bool | None = None
    search: str | None = None
    # The key of an agent of yours
    agent_key_id: UUID | None = None


class EffectEntry(BaseModel):
    """What Jess did outside, and why it was allowed (features §9)."""

    id: UUID
    title: str
    state: Literal["waiting", "running", "done", "failed", "uncertain", "asked_again"]
    problem: str | None
    # Your message in a chat, a rule of yours, or your yes to a card
    allowed_by: Literal["message", "rule", "approval"]
    message_id: UUID | None
    rule_id: UUID | None
    decision_id: UUID | None
    # Whether you are told of it: `silent` is only here
    level: Literal["ask", "tell", "silent"]
    # What the checks said of it
    reasons: list[str]


@dataclass(frozen=True)
class Entry:
    id: UUID
    created_at: datetime
    actor: Actor
    # The agent of yours that did it, as its key is named
    agent: str | None
    summary: str
    space_id: UUID | None
    failure: str | None
    undoes: UUID | None
    changes: list[RecordedChange]
    undo: UndoState
    changed_since: list[ChangedSince]
    # The effect outside Jess it is about, with why it was allowed
    effect: EffectEntry | None
    # Why Jess could do it; None for what you did, an undo, or a failure
    why: WhyCould | None
    # The name of each row it touched that has one (a task's title, a space's name), as it is now or as it last was
    names: dict[UUID, str]
    # "Why did you ping me?": what it told you of, each with why. Empty for any other entry
    notified: list[NotificationView]
    # What Jess changed by itself in its skills and scripts, before and after
    own_changes: list[OwnChange]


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
    if where.actors is not None:
        query = query.where(ChangeSet.actor.in_([actor.value for actor in where.actors]))
    if where.agent_key_id is not None:
        query = query.where(ChangeSet.agent_key_id == where.agent_key_id)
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


async def _names(session: AsyncSession, changes: Sequence[RecordedChange]) -> dict[UUID, str]:
    """Each row's name: as the row is now, else as the change set left it, else as it found it."""
    named: dict[str, set[UUID]] = defaultdict(set)
    names: dict[UUID, str] = {}
    for change in reversed(changes):
        if (column := _NAME_COLUMNS.get(change.table_name)) is None:
            continue
        named[change.table_name].add(change.row_id)
        for values in (change.before, change.after):
            if values and isinstance(values.get(column), str):
                names[change.row_id] = values[column]
    for table_name, row_ids in named.items():
        table = Base.metadata.tables[table_name]
        query = select(table.c.id, table.c[_NAME_COLUMNS[table_name]]).where(table.c.id.in_(row_ids))
        names.update(dict((await session.execute(query)).all()))
    return names


async def _effect(session: AsyncSession, changes: Sequence[RecordedChange]) -> EffectRow | None:
    """The effect as it is now: later entries say how it went on."""
    effect_id = next((change.row_id for change in changes if change.table_name == EffectRow.__tablename__), None)
    return None if effect_id is None else await session.get(EffectRow, effect_id)


async def _entry(session: AsyncSession, change_set: ChangeSet, changes: list[RecordedChange], *, undone: bool) -> Entry:
    since: list[ChangedSince] = []
    state: UndoState
    if change_set.undoes is not None or change_set.failure is not None or not changes or is_final(change_set.command):
        state = "not_undoable"
    elif undone:
        state = "undone"
    else:
        since = await changed_since(session, changes)
        state = "changed_since" if since else "available"
    effect = await _effect(session, changes)
    return Entry(
        id=change_set.id,
        created_at=change_set.created_at,
        actor=Actor(change_set.actor),
        agent=None,
        summary=change_set.summary,
        space_id=change_set.space_id,
        failure=change_set.failure,
        undoes=change_set.undoes,
        changes=changes,
        undo=state,
        changed_since=since,
        effect=None if effect is None else EffectEntry.model_validate(effect, from_attributes=True),
        why=await why_of(session, change_set, effect),
        names=await _names(session, changes),
        notified=[],
        own_changes=own_changes_in(changes),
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
    notified = await notified_in(session, ids)
    agents = await names_of(session, {cs.agent_key_id for cs in page if cs.agent_key_id is not None})
    entries = [
        replace(
            await _entry(session, cs, changes.get(cs.id, []), undone=cs.id in undone),
            notified=notified.get(cs.id, []),
            agent=None if cs.agent_key_id is None else agents.get(cs.agent_key_id),
        )
        for cs in page
    ]
    return Page(entries=entries, next_before=page[-1].id if more else None)
