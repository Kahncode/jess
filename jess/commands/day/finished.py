"""
What was finished in a day, read from the change sets that finished it.

Finishing a task early takes its blocks to come away (`jess.commands.planning.freeing`). The day still shows them,
done, where they were: the change set that removed them has their times. It is also what unticking undoes, so the
blocks and their events come back with the task.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.changes import RecordedChange, read_changes
from jess.commands.items.common import Status
from jess.commands.items.lifecycle import Complete
from jess.commands.layer import Actor
from jess.commands.scheduling.spans import Span
from jess.commands.series.engine import OccurrenceStatus
from jess.db.item_models import Item
from jess.db.models import ChangeSet
from jess.db.series_models import Occurrence, Series


@dataclass(frozen=True)
class Finish:
    change_set_id: UUID
    at: datetime


@dataclass
class Finished:
    """Each item finished in the day, by its last finish, and the blocks that went with it, as they were."""

    by_item: dict[UUID, Finish] = field(default_factory=dict)
    blocks: list[dict[str, Any]] = field(default_factory=list)


async def read_finished(session: AsyncSession, day: Span) -> Finished:
    """Those still done: one undone, or opened again since, isn't."""
    undo = aliased(ChangeSet)
    query = (
        select(ChangeSet.id, ChangeSet.created_at)
        .where(ChangeSet.command == Complete.command, ChangeSet.actor == Actor.YOU)
        .where(ChangeSet.created_at >= day.starts_at, ChangeSet.created_at < day.ends_at)
        .where(~exists().where(undo.undoes == ChangeSet.id))
        .order_by(ChangeSet.id)
    )
    sets = {row.id: row.created_at for row in await session.execute(query)}
    changes = await read_changes(session, list(sets)) if sets else {}
    still = await _still_done(session, [each for every in changes.values() for each in every])
    found = Finished()
    for change_set_id, at in sets.items():
        done = {still[each.row_id] for each in changes.get(change_set_id, ()) if each.row_id in still}
        found.by_item |= {item_id: Finish(change_set_id, at) for item_id in done}
        freed = (each.before for each in changes.get(change_set_id, ()) if _is_freed_block(each))
        found.blocks += [block for block in freed if block is not None and UUID(block["item_id"]) in done]
    return found


def _is_freed_block(change: RecordedChange) -> bool:
    return change.table_name == "blocks" and change.after is None


async def _still_done(session: AsyncSession, changes: list[RecordedChange]) -> dict[UUID, UUID]:
    """The item of each row a finish ended, an item's own or one of its times, by the row's id."""
    ended = {each.row_id for each in changes if each.after is not None and each.after.get("status") == Status.DONE}
    if not ended:
        return {}
    items = select(Item.id, Item.id.label("item_id")).where(Item.id.in_(ended), Item.status == Status.DONE)
    times = (
        select(Occurrence.id, Series.item_id)
        .join(Series, Series.id == Occurrence.series_id)
        .where(Occurrence.id.in_(ended), Occurrence.status == OccurrenceStatus.DONE)
    )
    return {row.id: row.item_id for row in (await session.execute(items.union_all(times))).all()}
