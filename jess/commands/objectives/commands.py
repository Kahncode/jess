"""
Choosing items for a week (features §7; tech §3.5, D83). Nothing here writes the item: its dates stay as they are.

An objective not done is a suggestion for the weeks after, worked out when read (`jess.commands.objectives.views`):
keeping it is choosing it again, and dismissing it is remembered on its last choice.
"""

import uuid
from datetime import date
from typing import Annotated, Self
from uuid import UUID

from pydantic import Field
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import OPEN_STATUSES, ItemClosedError, ItemNotFoundError, ItemView, get_item, quoted
from jess.commands.items.create import CreateItem, NewItem, example_item
from jess.commands.layer import Actor, Command, Done, NotFoundError, execute
from jess.commands.objectives.weeks import WEEK, Week, earlier_week, in_formats, same_week
from jess.db.models import Item, WeekObjective
from jess.db.user import require_user

ItemIds = Annotated[tuple[UUID, ...], Field(min_length=1, max_length=200)]
_EXAMPLE_WEEK = date(2027, 1, 4)


class NotChosenError(NotFoundError):
    def __init__(self, title: str) -> None:
        super().__init__(f"{quoted(title)} isn't an objective of that week")


class NotSuggestedError(NotFoundError):
    def __init__(self, title: str) -> None:
        super().__init__(f"{quoted(title)} isn't suggested for that week")


async def _choose(session: AsyncSession, item_ids: list[UUID], week: date) -> None:
    """Each item chosen for the week, once: one that is already stays, and a dismissal of that choice ends."""
    user_id = await require_user(session)
    rows = [{"id": uuid.uuid7(), "user_id": user_id, "item_id": item_id, "week": week} for item_id in item_ids]
    await session.execute(upsert(WeekObjective).values(rows).on_conflict_do_nothing())
    dismissed = update(WeekObjective).where(
        WeekObjective.item_id.in_(item_ids), same_week(week), WeekObjective.dismissed
    )
    await session.execute(dismissed.values(dismissed=False))


class ChooseForWeek(Command[None]):
    """Choose open items for a week: one, or several suggestions kept at once. All of them, or none."""

    command = "objectives.choose"
    item_ids: ItemIds
    week: Week

    async def apply(self, session: AsyncSession) -> Done[None]:
        ids, week = list(dict.fromkeys(self.item_ids)), await in_formats(session, self.week)
        items = list(await session.scalars(select(Item).where(Item.id.in_(ids))))
        if len(items) != len(ids):
            raise ItemNotFoundError
        if closed := next((item for item in items if item.status not in OPEN_STATUSES), None):
            raise ItemClosedError(closed.title)
        await _choose(session, ids, week)
        what = quoted(items[0].title) if len(items) == 1 else f"{len(items)} items"
        spaces = {item.space_id for item in items}
        space_id = spaces.pop() if len(spaces) == 1 else None
        return Done(f"Chose {what} for the week of {week.isoformat()}", None, space_id=space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        kept, new = await example_item(session, "Write the quote"), await example_item(session, "Call the bank")
        await execute(session, cls(item_ids=(kept.id,), week=_EXAMPLE_WEEK), actor=Actor.YOU)
        dismiss = DismissSuggestion(item_id=kept.id, week=_EXAMPLE_WEEK + WEEK)
        await execute(session, dismiss, actor=Actor.YOU)
        # One chosen again for the week it was dismissed from, one new
        return cls(item_ids=(kept.id, new.id), week=_EXAMPLE_WEEK)


class AddObjective(Command[ItemView], NewItem):
    """A new item, chosen for a week at once: one change set, so one undo."""

    command = "objectives.add"
    week: Week

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        week = await in_formats(session, self.week)
        new = CreateItem(**self.model_dump(exclude={"week"}, exclude_unset=True))
        item = (await new.apply(session)).value
        await _choose(session, [item.id], week)
        return Done(f"Added {quoted(item.title)} for the week of {week.isoformat()}", item, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        project = await example_item(session, "Taxes")
        return cls(title="Ask for the yearly statement", parent_id=project.id, week=_EXAMPLE_WEEK)


class RemoveFromWeek(Command[None]):
    """Take an item out of a week's objectives. The item stays, and its other weeks."""

    command = "objectives.remove"
    item_id: UUID
    week: Week

    async def apply(self, session: AsyncSession) -> Done[None]:
        item, week = await get_item(session, self.item_id), await in_formats(session, self.week)
        chosen = delete(WeekObjective).where(WeekObjective.item_id == item.id, same_week(week))
        if (await session.execute(chosen.returning(WeekObjective.id))).first() is None:
            raise NotChosenError(item.title)
        summary = f"Removed {quoted(item.title)} from the week of {week.isoformat()}"
        return Done(summary, None, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, "Renew the passport")
        await execute(session, ChooseForWeek(item_ids=(item.id,), week=_EXAMPLE_WEEK), actor=Actor.YOU)
        return cls(item_id=item.id, week=_EXAMPLE_WEEK)


class DismissSuggestion(Command[None]):
    """Stop suggesting an item for this week and later ones, until it is chosen again."""

    command = "objectives.dismiss"
    item_id: UUID
    # The week it is suggested for
    week: Week

    async def apply(self, session: AsyncSession) -> Done[None]:
        item, week = await get_item(session, self.item_id), await in_formats(session, self.week)
        choices = select(WeekObjective.id).where(WeekObjective.item_id == item.id)
        last = (await session.execute(choices.order_by(WeekObjective.week.desc()).limit(1))).scalar_one_or_none()
        # Not when it was chosen for this week or a later one meanwhile, on another device
        dismissed = update(WeekObjective).where(WeekObjective.id == last, earlier_week(week))
        found = await session.execute(dismissed.values(dismissed=True).returning(WeekObjective.id))
        if found.first() is None:
            raise NotSuggestedError(item.title)
        return Done(f"Stopped suggesting {quoted(item.title)}", None, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, "Compare boiler quotes")
        await execute(session, ChooseForWeek(item_ids=(item.id,), week=_EXAMPLE_WEEK), actor=Actor.YOU)
        return cls(item_id=item.id, week=_EXAMPLE_WEEK + WEEK)
