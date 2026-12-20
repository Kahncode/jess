"""Links between items: one `blocks` another, or `serves` it (features §3). They cross spaces; `blocks` never loops."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Self
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.items.common import Preset, count, get_item, lock_tree, quoted
from jess.commands.items.create import example_item
from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.db.models import ItemLink
from jess.db.user import require_user


class LinkKind(StrEnum):
    BLOCKS = "blocks"
    SERVES = "serves"


class LinkView(BaseModel):
    id: UUID
    kind: LinkKind
    from_item_id: UUID
    to_item_id: UUID
    created_at: datetime


class BlocksLoopError(CommandError):
    code = "blocks_loop"

    def __init__(self) -> None:
        super().__init__("An item can't block itself, even through others")


class LinkItselfError(CommandError):
    code = "link_itself"

    def __init__(self) -> None:
        super().__init__("An item can't be linked to itself")


class LinkNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such link")


async def _blocks(session: AsyncSession, item_id: UUID, other_id: UUID) -> bool:
    """Whether the item blocks the other one, directly or through others."""
    blocks = ItemLink.kind == LinkKind.BLOCKS
    ahead = select(ItemLink.to_item_id.label("id")).where(ItemLink.from_item_id == item_id, blocks)
    ahead = ahead.cte("ahead", recursive=True)
    link = aliased(ItemLink)
    ahead = ahead.union(select(link.to_item_id).where(link.from_item_id == ahead.c.id, link.kind == LinkKind.BLOCKS))
    return bool(await count(session, select(ahead.c.id).where(ahead.c.id == other_id)))


class Link(Command[LinkView]):
    """`from_item` blocks `to_item`, or serves it. Already linked so: nothing changes."""

    command = "items.link"
    kind: LinkKind
    from_item_id: UUID
    to_item_id: UUID

    async def apply(self, session: AsyncSession) -> Done[LinkView]:
        if self.from_item_id == self.to_item_id:
            raise LinkItselfError
        if self.kind == LinkKind.BLOCKS:
            # Locked first, so two requests can't make a loop together: the second one sees what the first did
            await lock_tree(session)
        source, target = await get_item(session, self.from_item_id), await get_item(session, self.to_item_id)
        if self.kind == LinkKind.BLOCKS and await _blocks(session, target.id, source.id):
            raise BlocksLoopError
        found = select(ItemLink).where(
            ItemLink.kind == self.kind, ItemLink.from_item_id == source.id, ItemLink.to_item_id == target.id
        )
        link = (await session.execute(found)).scalar_one_or_none()
        if link is None:
            values = {"id": uuid.uuid7(), "user_id": await require_user(session), **self.model_dump()}
            link = (await session.execute(insert(ItemLink).values(**values).returning(ItemLink))).scalar_one()
        summary = f"{quoted(source.title)} {self.kind.value} {quoted(target.title)}"
        return Done(summary, LinkView.model_validate(link, from_attributes=True), space_id=source.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        first = await example_item(session, "Get the permit")
        second = await example_item(session, "Build the shed", space_id=first.space_id)
        third = await example_item(session, "Paint the shed", space_id=first.space_id)
        await execute(session, cls(kind=LinkKind.BLOCKS, from_item_id=second.id, to_item_id=third.id), actor=Actor.YOU)
        return cls(kind=LinkKind.BLOCKS, from_item_id=first.id, to_item_id=second.id)


class Unlink(Command[None]):
    command = "items.unlink"
    link_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        link = (await session.execute(select(ItemLink).where(ItemLink.id == self.link_id))).scalar_one_or_none()
        if link is None:
            raise LinkNotFoundError
        source, target = await get_item(session, link.from_item_id), await get_item(session, link.to_item_id)
        await session.execute(delete(ItemLink).where(ItemLink.id == link.id))
        summary = f"{quoted(source.title)} no longer {link.kind} {quoted(target.title)}"
        return Done(summary, None, space_id=source.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        goal = await example_item(session, "Run 10 km", preset=Preset.GOAL)
        project = await example_item(session, "Training plan", preset=Preset.PROJECT, space_id=goal.space_id)
        link = Link(kind=LinkKind.SERVES, from_item_id=project.id, to_item_id=goal.id)
        return cls(link_id=(await execute(session, link, actor=Actor.YOU)).value.id)
