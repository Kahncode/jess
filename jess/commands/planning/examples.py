"""Planned blocks for the commands' examples."""

import uuid
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.create import example_item
from jess.commands.layer import Actor, ChangeSetRow, recording
from jess.db.planning_models import PlannedBlock
from jess.db.user import require_user

# Far enough that no example is ever in the past
DAY = datetime(2099, 1, 5, 9, tzinfo=UTC)
HOUR = timedelta(hours=1)


async def example_blocks(session: AsyncSession, *, pinned: bool = False) -> tuple[UUID, UUID]:
    """Two blocks of an hour, one after the other, of two items."""
    ids = (uuid.uuid7(), uuid.uuid7())
    items = [await example_item(session, title, estimate_min=60) for title in ("Write the outline", "Call the bank")]
    user_id = await require_user(session)
    async with recording(session, ChangeSetRow(actor=Actor.JESS, summary="Planned")):
        for index, (block_id, item) in enumerate(zip(ids, items, strict=True)):
            at = {"starts_at": DAY + index * HOUR, "ends_at": DAY + (index + 1) * HOUR, "pinned": pinned}
            values = {"id": block_id, "user_id": user_id, "item_id": item.id, "kind": "work"} | at
            await session.execute(insert(PlannedBlock).values(**values))
    return ids
