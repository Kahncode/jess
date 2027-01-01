"""What is held and no longer so (tech §3.12): settled, it never goes out."""

from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import OPEN_STATUSES, Owner
from jess.commands.series import clock
from jess.db.models import Item, PlannedBlock
from jess.db.notification_models import NotificationKind, NotificationReason, NotificationRow, NotificationState


async def settle(session: AsyncSession, ids: Collection[UUID]) -> None:
    said = {"reason": NotificationReason.SETTLED.value, "why": "It was settled before I could tell you."}
    over = update(NotificationRow).where(NotificationRow.id.in_(ids), NotificationRow.state == NotificationState.HELD)
    await session.execute(over.values(state=NotificationState.SETTLED.value, look_at=None, **said))


async def settle_together(session: AsyncSession) -> None:
    """The tasks you do together that were done, moved, taken out of the plan or whose time passed, as in quiet hours."""
    row = NotificationRow
    held = row.kind == NotificationKind.TOGETHER.value, row.state == NotificationState.HELD
    found = (await session.execute(select(row.id, row.material).where(*held).order_by(row.id))).all()
    over = [each for each, material in found if not await _still_so(session, material)]
    if over:
        await settle(session, over)


async def _still_so(session: AsyncSession, material: str) -> bool:
    block, (block_id, _, starts_at) = PlannedBlock, material.partition(":")
    query = select(block.id).join(Item, Item.id == block.item_id)
    query = query.where(block.id == UUID(block_id), block.starts_at == datetime.fromisoformat(starts_at))
    query = query.where(block.ends_at > clock.now(), Item.owner == Owner.TOGETHER, Item.status.in_(OPEN_STATUSES))
    return (await session.execute(query)).first() is not None
