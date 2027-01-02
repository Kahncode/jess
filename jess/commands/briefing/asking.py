"""How long a task took, as you say it in the wrap (features §10): kept on the task, and learned from each night (`jess.commands.pace`)."""

from typing import Self
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import ItemView, QuotesItemError, Status, Took, get_item, quoted, view
from jess.commands.items.create import example_item
from jess.commands.items.lifecycle import Complete
from jess.commands.layer import Actor, Command, Done, execute
from jess.db.item_models import Item

_SAID = {Took.QUICKER: "quicker than planned", Took.ABOUT_RIGHT: "about right", Took.LONGER: "longer than planned"}


class NotDoneError(QuotesItemError):
    code = "not_done"

    def __init__(self, item: Item) -> None:
        super().__init__(item, f"{quoted(item.title)} isn't done")


class SayHowLong(Command[ItemView]):
    command = "items.took"
    item_id: UUID
    took: Took

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        item = await get_item(session, self.item_id, lock=True)
        if item.status != Status.DONE:
            raise NotDoneError(item)
        await session.execute(update(Item).where(Item.id == item.id).values(took=self.took))
        await session.refresh(item)
        return Done(f"{quoted(item.title)}: {_SAID[self.took]}", view(item), space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, "Send the slides")
        await execute(session, Complete(item_id=item.id), actor=Actor.YOU)
        return cls(item_id=item.id, took=Took.LONGER)
