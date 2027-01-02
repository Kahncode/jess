"""A planned time you change, noted beside the change: what it says of the task's length is read each night."""

import uuid
from datetime import datetime
from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.series import clock
from jess.db.item_models import Item
from jess.db.pace_models import BlockChange
from jess.db.planning_models import PlannedBlock
from jess.db.user import require_user


async def note_change(
    session: AsyncSession, block_id: UUID, starts_at: datetime | None, ends_at: datetime | None
) -> None:
    """In a command of yours that changes a block, before it does. A block on a day alone has no length to compare."""
    row = PlannedBlock
    query = select(row.item_id, row.starts_at, row.ends_at, Item.splittable).join(Item, Item.id == row.item_id)
    was = (await session.execute(query.where(row.id == block_id))).one_or_none()
    if was is None or was.starts_at is None or was.ends_at is None or starts_at is None or ends_at is None:
        return
    if (was.starts_at, was.ends_at) == (starts_at, ends_at):
        return
    before = round((was.ends_at - was.starts_at).total_seconds() / 60)
    after = round((ends_at - starts_at).total_seconds() / 60)
    if before == after:
        kind = "moved"
    elif after > before:
        kind = "longer"
    else:
        # The rest of one that can be split goes elsewhere: it isn't shorter for that
        kind = "split" if was.splittable else "shorter"
    values = {"id": uuid.uuid7(), "user_id": await require_user(session), "item_id": was.item_id, "block_id": block_id}
    values |= {"kind": kind, "minutes_before": before, "minutes_after": after, "at": clock.now()}
    await session.execute(insert(BlockChange).values(**values))
