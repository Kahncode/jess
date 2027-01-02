"""
Where an item sits: under which parent, in which space (features §4, tech §2.2).

At most one parent per item, never in a loop, and an item always has its parent's space: moving an item moves
everything under it. Moving everything out of a space, finished and dropped items included, lets it be removed.
"""

from typing import Self
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.circles import check_moved
from jess.commands.items.common import (
    ItemView,
    Preset,
    Status,
    count,
    get_item,
    items_word,
    lock_tree,
    quoted,
    subtree,
    view,
)
from jess.commands.items.create import example_item, example_space
from jess.commands.items.lifecycle import Drop, ParentDroppedError
from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.spaces import SpaceNotFoundError
from jess.db.models import Item, Space


class ParentLoopError(CommandError):
    code = "parent_loop"

    def __init__(self) -> None:
        super().__init__("An item can't go inside itself, nor inside anything under it")


async def _space_name(session: AsyncSession, space_id: UUID) -> str:
    name = (await session.execute(select(Space.name).where(Space.id == space_id))).scalar_one_or_none()
    if name is None:
        raise SpaceNotFoundError
    return name


async def _move_tree(session: AsyncSession, item_id: UUID, space_id: UUID) -> int:
    """Move the item and everything under it to the space, in one statement: how many items moved."""
    statement = update(Item).where(Item.id.in_(subtree(item_id)), Item.space_id != space_id).values(space_id=space_id)
    return (await session.execute(statement)).rowcount  # pyright: ignore[reportAttributeAccessIssue]


async def _new_parent(session: AsyncSession, item_id: UUID, parent_id: UUID) -> Item:
    parent = await get_item(session, parent_id)
    if await count(session, select(Item.id).where(Item.id.in_(subtree(item_id)), Item.id == parent.id)):
        raise ParentLoopError
    if parent.status == Status.DROPPED:
        raise ParentDroppedError(parent)
    return parent


async def put_under(session: AsyncSession, item_id: UUID, parent_id: UUID | None) -> str:
    """`ChangeParent` without `check_moved`, which the caller runs once all that moves has: what it did, in words."""
    # Locked first, so two requests can't make a loop together: the second one sees what the first did
    await lock_tree(session)
    item = await get_item(session, item_id)
    title = quoted(item.title)
    parent = None if parent_id is None else await _new_parent(session, item.id, parent_id)
    await session.execute(update(Item).where(Item.id == item.id).values(parent_id=parent_id))
    if parent is None:
        return f"Moved {title} out of its parent"
    await _move_tree(session, item.id, parent.space_id)
    return f"Moved {title} into {quoted(parent.title)}"


class ChangeParent(Command[ItemView]):
    """Put the item under another parent, or under none. It moves to the parent's space, with everything under it."""

    command = "items.change_parent"
    item_id: UUID
    parent_id: UUID | None

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        summary = await put_under(session, self.item_id, self.parent_id)
        await check_moved(session, [self.item_id])
        item = await get_item(session, self.item_id)
        return Done(summary, view(item), space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        task = await example_item(session, "Book the room")
        await example_item(session, "Ask for a quote", parent_id=task.id)
        project = await example_item(session, "Offsite", preset=Preset.PROJECT)
        return cls(item_id=task.id, parent_id=project.id)


class MoveToSpace(Command[ItemView]):
    """Move an item to another space on its own, out of its parent if it has one, with everything under it."""

    command = "items.move_to_space"
    item_id: UUID
    space_id: UUID

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        # As it may leave its parent
        await lock_tree(session)
        item = await get_item(session, self.item_id)
        name = await _space_name(session, self.space_id)
        summary = f'Moved {quoted(item.title)} to "{name}"'
        if item.parent_id is not None:
            # One change set, so one undo puts it back in its parent: an item always has its parent's space
            parent = await get_item(session, item.parent_id)
            await session.execute(update(Item).where(Item.id == item.id).values(parent_id=None))
            await check_moved(session, [item.id])
            summary = f'Moved {quoted(item.title)} out of {quoted(parent.title)} to "{name}"'
        moved = await _move_tree(session, item.id, self.space_id)
        if moved > 1:
            summary += f", with {items_word(moved - 1)} under it"
        item = await get_item(session, item.id)
        return Done(summary, view(item), space_id=self.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        project = await example_item(session, "Garden", preset=Preset.PROJECT)
        await example_item(session, "Plant the roses", parent_id=project.id)
        return cls(item_id=project.id, space_id=await example_space(session))


class MoveSpaceContents(Command[int]):
    """Move every item of a space to another, finished and dropped ones included, so it can be removed."""

    command = "items.move_space_contents"
    from_space_id: UUID
    to_space_id: UUID

    async def apply(self, session: AsyncSession) -> Done[int]:
        source, target = await _space_name(session, self.from_space_id), await _space_name(session, self.to_space_id)
        statement = update(Item).where(Item.space_id == self.from_space_id, Item.space_id != self.to_space_id)
        moved: int = (await session.execute(statement.values(space_id=self.to_space_id))).rowcount  # pyright: ignore[reportAttributeAccessIssue]
        summary = f'Moved everything in "{source}" to "{target}": {items_word(moved)}'
        return Done(summary, moved, space_id=self.to_space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        project = await example_item(session, "Old clients", preset=Preset.PROJECT)
        await example_item(session, "Send the last invoice", parent_id=project.id)
        dropped = await example_item(session, "An idea", space_id=project.space_id)
        await execute(session, Drop(item_id=dropped.id), actor=Actor.YOU)
        return cls(from_space_id=project.space_id, to_space_id=await example_space(session))
