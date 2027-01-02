"""The projects something is in: for what the Inbox shows beside a card, and for what a model's call is charged to."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Preset
from jess.db.models import Item


async def projects_above(session: AsyncSession, item_id: UUID | None) -> list[tuple[UUID, str]]:
    """The item itself, if it is a project, then every project up its parents, the nearest first: ids and titles."""
    found: list[tuple[UUID, str]] = []
    seen: set[UUID] = set()
    while item_id is not None and item_id not in seen:
        seen.add(item_id)
        row = (await session.execute(select(Item.title, Item.preset, Item.parent_id).where(Item.id == item_id))).first()
        if row is None:
            break
        if row.preset == Preset.PROJECT:
            found.append((item_id, row.title))
        item_id = row.parent_id
    return found


async def project_of(session: AsyncSession, parent_id: UUID | None) -> str | None:
    """The title of the project the item is in, the nearest one up its parents; None: on its own."""
    return next((title for _, title in await projects_above(session, parent_id)), None)


async def nearest_project(session: AsyncSession, item_id: UUID | None) -> UUID | None:
    """The item itself when it is a project, or the first one above it."""
    return next((each for each, _ in await projects_above(session, item_id)), None)
