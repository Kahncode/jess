"""
Choosing items for a week (features §7; tech §3.5, D83). Nothing here writes the item: its dates stay as they are.

An objective not done is a suggestion for the weeks after, worked out when read (`jess.commands.objectives.views`):
keeping it is choosing it again, and dismissing it is remembered on its last choice.
"""

import uuid
from collections.abc import Collection
from datetime import date
from typing import Annotated, Self
from uuid import UUID

from pydantic import Field
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import OPEN_STATUSES, ItemClosedError, ItemNotFoundError, ItemView, get_item, quoted
from jess.commands.items.create import CreateItem, NewItem, example_item
from jess.commands.layer import Actor, Command, Done, NotFoundError, execute
from jess.commands.objectives.weeks import WEEK, Week, earlier_week, in_formats, same_week
from jess.db.models import Item, WeekObjective
from jess.db.user import require_user

ItemIds = Annotated[tuple[UUID, ...], Field(min_length=1, max_length=200)]
SuggestedIds = Annotated[tuple[UUID, ...], Field(max_length=200)]
_EXAMPLE_WEEK = date(2027, 1, 4)


class NotChosenError(NotFoundError):
    def __init__(self, title: str) -> None:
        super().__init__(f"{quoted(title)} isn't an objective of that week")


class NotSuggestedError(NotFoundError):
    def __init__(self, title: str) -> None:
        super().__init__(f"{quoted(title)} isn't suggested for that week")


async def choose(session: AsyncSession, item_ids: list[UUID], week: date) -> None:
    """Each item chosen for the week, once: one that is already stays, and a dismissal of that choice ends."""
    user_id = await require_user(session)
    rows = [{"id": uuid.uuid7(), "user_id": user_id, "item_id": item_id, "week": week} for item_id in item_ids]
    await session.execute(upsert(WeekObjective).values(rows).on_conflict_do_nothing())
    dismissed = update(WeekObjective).where(
        WeekObjective.item_id.in_(item_ids), same_week(week), WeekObjective.dismissed
    )
    await session.execute(dismissed.values(dismissed=False))


async def open_items(session: AsyncSession, item_ids: Collection[UUID]) -> list[Item]:
    """All of them, still to do; refused otherwise."""
    items = list(await session.scalars(select(Item).where(Item.id.in_(item_ids))))
    if len(items) != len(item_ids):
        raise ItemNotFoundError
    if closed := next((item for item in items if item.status not in OPEN_STATUSES), None):
        raise ItemClosedError(closed)
    return items


async def dismiss(session: AsyncSession, item_ids: Collection[UUID], week: date) -> int:
    """Stop suggesting these for the week, on each one's last choice; how many were suggested."""
    last = (
        select(WeekObjective.id)
        .where(WeekObjective.item_id.in_(item_ids))
        .order_by(WeekObjective.item_id, WeekObjective.week.desc())
        .ext(distinct_on(WeekObjective.item_id))
    )
    # Not when it was chosen for this week or a later one meanwhile, on another device
    dismissed = update(WeekObjective).where(WeekObjective.id.in_(last), earlier_week(week))
    found = await session.execute(dismissed.values(dismissed=True).returning(WeekObjective.id))
    return len(found.all())


class ChooseForWeek(Command[None]):
    """Choose open items for a week: one, or several suggestions kept at once. All of them, or none."""

    command = "objectives.choose"
    item_ids: ItemIds
    week: Week

    async def apply(self, session: AsyncSession) -> Done[None]:
        ids, week = list(dict.fromkeys(self.item_ids)), await in_formats(session, self.week)
        items = await open_items(session, ids)
        await choose(session, ids, week)
        from jess.commands.planning.arriving import look_again  # noqa: PLC0415 - planning reads the objectives

        for each in ids:
            # A new task is for this week now
            await look_again(session, each)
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


class KeepSuggestions(Command[None]):
    """
    Settle a week's suggestions at once: those kept are chosen for it, the others stop being suggested. One undo.

    One to leave that isn't suggested any more, finished or chosen meanwhile on another device, needs nothing.
    """

    command = "objectives.keep"
    kept: SuggestedIds
    left: SuggestedIds
    # The week they are suggested for
    week: Week

    async def apply(self, session: AsyncSession) -> Done[None]:
        week, left = await in_formats(session, self.week), set(self.left) - set(self.kept)
        if self.kept:
            await ChooseForWeek(item_ids=self.kept, week=self.week).apply(session)
        if left:
            await dismiss(session, left, week)
        return Done(f"Kept {len(set(self.kept))} and left {len(left)} for the week of {week.isoformat()}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        kept, left = await example_item(session, "Write the quote"), await example_item(session, "Call the bank")
        await execute(session, ChooseForWeek(item_ids=(kept.id, left.id), week=_EXAMPLE_WEEK), actor=Actor.YOU)
        return cls(kept=(kept.id,), left=(left.id,), week=_EXAMPLE_WEEK + WEEK)


class AddObjective(Command[ItemView], NewItem):
    """A new item, chosen for a week at once: one change set, so one undo."""

    command = "objectives.add"
    week: Week
    tainted: bool = False

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        week = await in_formats(session, self.week)
        new = CreateItem(**self.model_dump(exclude={"week"}, exclude_unset=True))
        item = (await new.apply(session)).value
        await choose(session, [item.id], week)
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
        if not await dismiss(session, [item.id], week):
            raise NotSuggestedError(item.title)
        return Done(f"Stopped suggesting {quoted(item.title)}", None, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, "Compare boiler quotes")
        await execute(session, ChooseForWeek(item_ids=(item.id,), week=_EXAMPLE_WEEK), actor=Actor.YOU)
        return cls(item_id=item.id, week=_EXAMPLE_WEEK + WEEK)
