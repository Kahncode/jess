"""What a plan is made from, as the database has it: the blocks there are, and the titles of what is planned."""

from collections.abc import Collection
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.planning.blocks import BlockNow
from jess.db.item_models import Item
from jess.db.planning_models import PlannedBlock


async def read_blocks(
    session: AsyncSession, every: Collection[UUID], starts_at: datetime, today: date
) -> list[BlockNow]:
    """The blocks of this week and later ones, and all those of what is to be planned. Travel is in your calendar, as busy."""
    row = PlannedBlock
    query = (
        select(row)
        .where(or_(row.on_date.is_(None), row.on_date >= today))
        .where(or_(row.ends_at > starts_at, row.on_date >= today, row.item_id.in_(every)))
        .order_by(row.starts_at, row.id)
        .execution_options(populate_existing=True)
    )
    return [as_found(each) for each in (await session.execute(query)).scalars()]


def as_found(row: PlannedBlock) -> BlockNow:
    names = ("id", "item_id", "kind", "starts_at", "ends_at", "on_date", "pinned")
    return BlockNow(**{name: getattr(row, name) for name in names}, event_id=row.google_event_id)


async def read_titles(session: AsyncSession, ids: Collection[UUID]) -> dict[UUID, str]:
    query = select(Item.id, Item.title).where(Item.id.in_(ids))
    return {row.id: row.title for row in await session.execute(query)}
