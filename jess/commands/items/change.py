"""Change an item's title, preset and facets, and its status between the open ones (features §3)."""

from datetime import date
from typing import Literal, Self
from uuid import UUID

from pydantic import model_validator
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import (
    FACETS,
    ItemDroppedError,
    ItemView,
    Preset,
    Priority,
    Status,
    Title,
    close_waits,
    get_item,
    quoted,
    view,
)
from jess.commands.items.create import Facets, example_item
from jess.commands.layer import Command, Done
from jess.db.models import Item

# What the summary calls each field
_WORDS = {
    "title": "title",
    "preset": "kind",
    "status": "status",
    "priority": "priority",
    "owner": "owner",
    "done_kind": "done state",
    "due": "due date",
    "estimate_min": "estimate",
    "mode": "mode",
    "place_id": "place",
    "splittable": "splittable",
    "fixed": "fixed",
    "reach_people": "whether it needs to reach its people",
    "time_box_start": "time box",
    "review_rhythm": "review rhythm",
    "jess_paused": "paused for me",
}
_NEVER_EMPTY = {"title", "preset", "status", "owner", "done_kind", "splittable", "fixed", "reach_people", "jess_paused"}


class ItemChanges(Facets):
    """
    The fields to change; the others stay. A facet given as null is cleared.

    The status changes here only between the open ones, not started, planned and in progress: waiting, done, set
    aside and dropped have their own commands. Leaving waiting ends the wait; leaving done reopens the item.
    """

    title: Title | None = None
    preset: Preset | None = None
    status: Literal[Status.NOT_STARTED, Status.PLANNED, Status.IN_PROGRESS] | None = None

    @model_validator(mode="after")
    def _not_emptied(self) -> Self:
        if emptied := sorted(name for name in _NEVER_EMPTY & self.model_fields_set if getattr(self, name) is None):
            msg = f"These can't be emptied: {', '.join(emptied)}"
            raise ValueError(msg)
        return self


async def _tell_the_plan(session: AsyncSession, item_id: UUID, changed: list[str]) -> None:
    from jess.commands.planning.arriving import look_again  # noqa: PLC0415 - planning uses the items' commands
    from jess.commands.planning.settled import settle  # noqa: PLC0415

    await look_again(session, item_id)
    if {"due", "estimate_min"} & set(changed):
        # What the card asked isn't so any more: the next check says whether it still doesn't fit
        await settle(session, [item_id], over=True)


async def _ask_again(session: AsyncSession, item_id: UUID) -> None:
    from jess.commands.captures.asking import ask_again  # noqa: PLC0415 - sorting uses the items' commands
    from jess.commands.reminders.closing import open_again  # noqa: PLC0415 - reminders read items

    await ask_again(session, [item_id])
    await open_again(session, [item_id])


class ChangeItem(Command[ItemView], ItemChanges):
    command = "items.change"
    item_id: UUID

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        item = await get_item(session, self.item_id)
        if item.status == Status.DROPPED:
            raise ItemDroppedError(item)
        fields = ("title", "preset", "status", *FACETS)
        values = {name: getattr(self, name) for name in fields if name in self.model_fields_set}
        changed = [name for name, value in values.items() if value != getattr(item, name)]
        reopened = "status" in changed and item.status == Status.DONE
        if "status" in changed:
            if item.status == Status.WAITING:
                await close_waits(session, [item.id])
            if item.status == Status.DONE:
                values["done_at"] = None
        if item.due_at_risk and {"due", "estimate_min"} & set(changed):
            # Not known until the next replan
            values["due_at_risk"] = False
        if values:
            await session.execute(update(Item).where(Item.id == item.id).values(**values))
            if reopened:
                await _ask_again(session, item.id)
            await _tell_the_plan(session, item.id, changed)
        item = await get_item(session, item.id)
        words = ", ".join(dict.fromkeys(_WORDS.get(name, "time box") for name in changed))
        summary = f"Changed {quoted(item.title)}: {words}" if words else f"Changed {quoted(item.title)}"
        return Done(summary, view(item), space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, "Call the bank", due=date(2027, 2, 1))
        return cls(
            item_id=item.id,
            title="Call the bank about the rate",
            status=Status.IN_PROGRESS,
            priority=Priority.URGENT,
            due=None,
            estimate_min=15,
            time_box_start=date(2027, 1, 1),
            time_box_end=date(2027, 1, 31),
        )
