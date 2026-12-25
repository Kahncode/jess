"""Adding a task to a day: time planned on that day alone (`blocks.on_date`), which no replan moves."""

import uuid
from datetime import date
from typing import Annotated, Self

from pydantic import Field
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import ItemView, quoted
from jess.commands.items.create import CreateItem, NewItem, example_item
from jess.commands.layer import Command, Done
from jess.db.planning_models import PlannedBlock
from jess.db.user import require_user

Day = Annotated[date, Field(ge=date(2000, 1, 1), le=date(2200, 1, 1))]


class AddToDay(Command[ItemView], NewItem):
    """A new item, on a day with no time of its own: one change set, so one undo."""

    command = "day.add"
    day: Day

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        new = CreateItem(**self.model_dump(exclude={"day"}, exclude_unset=True))
        item = (await new.apply(session)).value
        ids = {"id": uuid.uuid7(), "user_id": await require_user(session), "item_id": item.id}
        await session.execute(insert(PlannedBlock).values(**ids, kind="work", on_date=self.day))
        return Done(f"Added {quoted(item.title)}", item, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        project = await example_item(session, "Taxes")
        return cls(title="Find the receipts", parent_id=project.id, day=date(2027, 1, 4))
