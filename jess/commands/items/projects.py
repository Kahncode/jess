"""The project something is in, for what the Inbox shows beside a card."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Preset
from jess.db.models import Item


async def project_of(session: AsyncSession, parent_id: UUID | None) -> str | None:
    """The title of the project the item is in, the nearest one up its parents; None: on its own."""
    seen: set[UUID] = set()
    while parent_id is not None and parent_id not in seen:
        seen.add(parent_id)
        row = (
            await session.execute(select(Item.title, Item.preset, Item.parent_id).where(Item.id == parent_id))
        ).first()
        if row is None:
            return None
        if row.preset == Preset.PROJECT:
            return row.title
        parent_id = row.parent_id
    return None
