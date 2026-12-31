"""What a piece became, and the version it has now: another than the one written down says it was changed in Jess since."""

from collections.abc import Awaitable, Callable, Iterable
from uuid import UUID

from sqlalchemy import Text, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.brain_models import BrainPage
from jess.db.change_models import Change
from jess.db.item_models import Item
from jess.db.source_models import SourceRow

type Versions = Callable[[AsyncSession, list[UUID]], Awaitable[dict[UUID, str]]]


async def _items(session: AsyncSession, ids: list[UUID]) -> dict[UUID, str]:
    """The last change recorded of each: Jess's too, as when it set another due day."""
    query = (
        select(Change.row_id, func.max(cast(Change.id, Text)).label("version"))
        .join(Item, Item.id == Change.row_id)
        .where(Change.table_name == Item.__tablename__, Change.row_id.in_(ids))
        .group_by(Change.row_id)
    )
    return {each.row_id: each.version for each in await session.execute(query)}


async def _pages(session: AsyncSession, ids: list[UUID]) -> dict[UUID, str]:
    query = select(BrainPage.id, BrainPage.version).where(BrainPage.id.in_(ids))
    return {each.id: each.version for each in await session.execute(query)}


async def _sources(session: AsyncSession, ids: list[UUID]) -> dict[UUID, str]:
    """A file never changes: its version is its content's hash."""
    query = select(SourceRow.id, SourceRow.sha256).where(SourceRow.id.in_(ids), SourceRow.sha256.is_not(None))
    return {each.id: each.sha256 for each in await session.execute(query)}


# Stored with each piece: never rename one. Whatever else a piece can become gets its own line here
KINDS: dict[str, Versions] = {"item": _items, "page": _pages, "source": _sources}


async def versions_now(session: AsyncSession, became: Iterable[tuple[str, str]]) -> dict[tuple[str, str], str]:
    """By kind and id. One that is gone has none."""
    asked: dict[str, list[UUID]] = {}
    for kind, ref in became:
        asked.setdefault(kind, []).append(UUID(ref))
    found: dict[tuple[str, str], str] = {}
    for kind, ids in asked.items():
        found |= {(kind, str(each)): version for each, version in (await KINDS[kind](session, ids)).items()}
    return found
