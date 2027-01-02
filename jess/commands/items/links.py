"""Links between items: one `blocks` another, or `serves` it (features §3). They cross spaces; `blocks` never loops."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any, Self
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import (
    ItemRef,
    Preset,
    QuotesItemError,
    count,
    get_item,
    lock_tree,
    quoted,
    subtree,
)
from jess.commands.items.create import example_item
from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.db.models import Item, ItemLink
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


class BlocksLoopError(QuotesItemError):
    """`chain`: each waits for the next one already, from the one that was to come first to the one to come after it."""

    code = "blocks_loop"

    def __init__(self, chain: list[ItemRef]) -> None:
        waits = ", which waits for ".join(quoted(each.title) for each in chain[1:])
        super().__init__(
            chain[0], f"{quoted(chain[0].title)} already waits for {waits}: they can't wait for each other", *chain[1:]
        )
        self.chain = chain

    def details(self) -> dict[str, Any]:
        return {"chain": [each.model_dump(mode="json") for each in self.chain]}


class BlocksWhatIsInItError(QuotesItemError):
    """It is done only once what is under it is, so that can't wait for it."""

    code = "blocks_what_is_in_it"

    def __init__(self, item: Item, inside: Item) -> None:
        refs = [ItemRef(id=each.id, title=each.title) for each in (item, inside)]
        super().__init__(item, f"{quoted(inside.title)} is in {quoted(item.title)}, so it can't wait for it", *refs)


class LinkItselfError(CommandError):
    code = "link_itself"

    def __init__(self) -> None:
        super().__init__("An item can't be linked to itself")


class LinkNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such link")


async def _waits_through(session: AsyncSession, item_id: UUID, other_id: UUID) -> list[UUID]:
    """The shortest way the item waits for the other already, each waiting for the next. Empty: it doesn't."""
    # What each was found from, a step further from the item at each turn
    found: dict[UUID, UUID | None] = {item_id: None}
    last = [item_id]
    while last and other_id not in found:
        query = select(ItemLink.from_item_id, ItemLink.to_item_id).order_by(ItemLink.id)
        query = query.where(ItemLink.kind == LinkKind.BLOCKS, ItemLink.to_item_id.in_(last))
        last = []
        for blocker, blocked in (await session.execute(query)).all():
            if blocker not in found:
                found[blocker] = blocked
                last.append(blocker)
    if other_id not in found:
        return []
    chain: list[UUID] = []
    at: UUID | None = other_id
    while at is not None:
        chain.append(at)
        at = found[at]
    return chain[::-1]


async def _check_blocks(session: AsyncSession, source: Item, target: Item) -> None:
    """Refused when the target would wait for itself."""
    if chain := await _waits_through(session, source.id, target.id):
        rows = await session.execute(select(Item.id, Item.title).where(Item.id.in_(chain)))
        titles = {row.id: row.title for row in rows}
        # An agent's key names only those it can see
        raise BlocksLoopError([ItemRef(id=each, title=titles[each]) for each in chain if each in titles])
    if await count(session, select(Item.id).where(Item.id.in_(subtree(source.id)), Item.id == target.id)):
        raise BlocksWhatIsInItError(source, target)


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
        if self.kind == LinkKind.BLOCKS:
            await _check_blocks(session, source, target)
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
