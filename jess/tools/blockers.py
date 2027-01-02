"""The tools on what an item waits for (features §3, D220): add and remove what blocks it. Reading it is `items_read`."""

from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from jess.commands.items.links import Link, LinkKind, Unlink
from jess.commands.items.read import ItemDetail, read_item
from jess.commands.layer import Actor, Command, execute
from jess.db.item_models import ItemLink
from jess.tools.registry import Call, Result, tool


class BlockersWanted(BaseModel):
    """In "the invitations wait for the venue", `item_id` is the invitations, and the venue is added."""

    model_config = ConfigDict(extra="forbid")
    item_id: UUID = Field(description="The one that waits")
    add: tuple[UUID, ...] = Field(default=(), max_length=20, description="What has to be done before it")
    remove: tuple[UUID, ...] = Field(default=(), max_length=20, description="What it no longer waits for")


@tool(
    "items_set_blockers",
    "Change what an item waits for: other items that have to be done before it. It isn't planned before them. Find each"
    " by its name with items_search first. What it waits for now is in the links of items_read: kind blocks, direction"
    " from.",
    BlockersWanted,
    answers=ItemDetail,
    commands=(Link, Unlink),
)
async def set_blockers(call: Call, wanted: BlockersWanted) -> Result:
    async with call.transaction() as session:
        there = select(ItemLink.id).where(ItemLink.kind == LinkKind.BLOCKS, ItemLink.to_item_id == wanted.item_id)
        gone = await session.scalars(there.where(ItemLink.from_item_id.in_(wanted.remove)).order_by(ItemLink.id))
        commands: list[Command[Any]] = [Unlink(link_id=each) for each in gone.all()]
        commands += [Link(kind=LinkKind.BLOCKS, from_item_id=each, to_item_id=wanted.item_id) for each in wanted.add]
        said = [(await execute(session, each, actor=Actor.JESS)).summary for each in commands]
        item = await read_item(session, wanted.item_id)
    return Result("; ".join(filter(None, said)) or "Nothing to change", item)
