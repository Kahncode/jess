"""
Finishing, dropping and bringing back items (features §3).

Drop is the only way to get rid of an item: nothing is deleted. A dropped item takes the open items under it, all
marked with one `drop_id`, so bringing it back brings back exactly what was dropped with it. Finishing an item with
open items under it is refused with their number, unless the request says to drop them too.
"""

import uuid
from datetime import date
from typing import Any, Self
from uuid import UUID

from sqlalchemy import Select, func, select, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import (
    OPEN_STATUSES,
    ItemDroppedError,
    ItemView,
    Preset,
    QuotesItemError,
    Status,
    close_waits,
    get_item,
    items_word,
    quoted,
    subtree,
    view,
)
from jess.commands.items.create import example_item
from jess.commands.items.waiting import SetWaiting
from jess.commands.layer import Actor, AgentsRight, Command, Done, execute
from jess.commands.series.engine import finish, oldest_open, said
from jess.db.models import Item, WaitingOn


class OpenItemsError(QuotesItemError):
    """Finishing an item with open items under it: refused, with their number, so nothing is planned for them."""

    code = "open_items"

    def __init__(self, item: Item, number: int) -> None:
        super().__init__(item, f"{items_word(number)} under {quoted(item.title)} still open")
        self.number = number

    def details(self) -> dict[str, Any]:
        return {"open": self.number}


class ParentDroppedError(QuotesItemError):
    code = "parent_dropped"

    def __init__(self, parent: Item) -> None:
        super().__init__(parent, f"It is inside {quoted(parent.title)}, which is dropped: bring that back first")


def _open_under(item_id: UUID) -> Select[UUID]:
    return select(Item.id).where(Item.id.in_(subtree(item_id)), Item.id != item_id, Item.status.in_(OPEN_STATUSES))


async def drop(session: AsyncSession, item_ids: list[UUID]) -> None:
    """Drop these items, as one drop: they come back together."""
    from jess.commands.reminders.closing import close_cards  # noqa: PLC0415 - reminders read items

    await close_waits(session, item_ids)
    statement = update(Item).where(Item.id.in_(item_ids))
    await session.execute(statement.values(status_before_drop=Item.status, status=Status.DROPPED, drop_id=uuid.uuid7()))
    await _free(session, item_ids)
    await close_cards(session, item_ids)


async def _free(session: AsyncSession, item_ids: list[UUID]) -> None:
    from jess.commands.captures.asking import close_questions  # noqa: PLC0415 - sorting uses the items' commands
    from jess.commands.planning.freeing import free_blocks  # noqa: PLC0415 - so does planning

    await free_blocks(session, item_ids)
    await close_questions(session, item_ids)


async def _example_project(session: AsyncSession) -> ItemView:
    """A project with a sub-project, open tasks, a task already done and one waiting."""
    project = await example_item(session, "Move house", preset=Preset.PROJECT)
    part = await example_item(session, "Packing", preset=Preset.PROJECT, parent_id=project.id)
    for title in ("Book the van", "Tell the bank"):
        await example_item(session, title, parent_id=project.id)
    for title in ("Buy boxes", "Pack the books"):
        await example_item(session, title, parent_id=part.id)
    done = await example_item(session, "Find a van", parent_id=project.id)
    await execute(session, Complete(item_id=done.id), actor=Actor.YOU)
    waiting = await example_item(session, "Get the keys", parent_id=part.id)
    await execute(
        session,
        SetWaiting(item_id=waiting.id, who="The agency", what="The keys", chase_on=date(2027, 1, 8)),
        actor=Actor.YOU,
    )
    return project


class Complete(Command[ItemView]):
    """
    Finish an item. With open items under it, refused with their number, unless `drop_open`: dropped with it.

    A repeating item stays: its oldest open occurrence is finished instead (features §3).
    """

    command = "items.complete"
    agents_right = AgentsRight.UPDATE
    item_id: UUID
    drop_open: bool = False

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        from jess.commands.reminders.closing import close_cards, close_occurrence  # noqa: PLC0415 - reminders read items

        item = await get_item(session, self.item_id)
        if item.status == Status.DROPPED:
            raise ItemDroppedError(item)
        if (occurrence := await oldest_open(session, item.id, lock=True)) is not None:
            await finish(session, occurrence)
            await _free(session, [item.id])
            await close_occurrence(session, occurrence.id)
            summary = f"Finished {quoted(item.title)} of {said(occurrence)}"
            return Done(summary, view(item), space_id=item.space_id)
        summary = f"Finished {quoted(item.title)}"
        if open_ids := list((await session.execute(_open_under(item.id))).scalars()):
            if not self.drop_open:
                raise OpenItemsError(item, len(open_ids))
            await drop(session, open_ids)
            summary += f", with {items_word(len(open_ids))} under it dropped"
        if item.status != Status.DONE:
            await close_waits(session, [item.id])
            statement = update(Item).where(Item.id == item.id)
            await session.execute(statement.values(status=Status.DONE, done_at=func.now()))
            await _free(session, [item.id])
            await close_cards(session, [item.id])
        item = await get_item(session, item.id)
        return Done(summary, view(item), space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        project = await _example_project(session)
        return cls(item_id=project.id, drop_open=True)


class Drop(Command[ItemView]):
    """Drop an item, with every open item under it, in one change set."""

    command = "items.drop"
    item_id: UUID

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        item = await get_item(session, self.item_id)
        summary = f"Dropped {quoted(item.title)}"
        if item.status != Status.DROPPED:
            open_ids = list((await session.execute(_open_under(item.id))).scalars())
            await drop(session, [item.id, *open_ids])
            if open_ids:
                summary += f", with {items_word(len(open_ids))} under it"
        item = await get_item(session, item.id)
        return Done(summary, view(item), space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(item_id=(await _example_project(session)).id)


class BringBack(Command[ItemView]):
    """Bring back a dropped item, with everything dropped with it, each as it was: a wait is open again."""

    command = "items.bring_back"
    item_id: UUID

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        from jess.commands.captures.asking import ask_again  # noqa: PLC0415 - sorting uses the items' commands
        from jess.commands.reminders.closing import open_again  # noqa: PLC0415 - reminders read items

        item = await get_item(session, self.item_id)
        if item.status != Status.DROPPED:
            return Done(f"Brought back {quoted(item.title)}", view(item), space_id=item.space_id)
        if item.parent_id is not None and (parent := await get_item(session, item.parent_id)).status == Status.DROPPED:
            raise ParentDroppedError(parent)
        query = select(Item.id).where(Item.id.in_(subtree(item.id)), Item.drop_id == item.drop_id)
        ids = list((await session.execute(query)).scalars())
        waiting = select(Item.id).where(Item.id.in_(ids), Item.status_before_drop == Status.WAITING)
        waited = list((await session.execute(waiting)).scalars())
        await session.execute(
            update(Item)
            .where(Item.id.in_(ids))
            .values(status=Item.status_before_drop, status_before_drop=None, drop_id=None)
        )
        # The wait each one had when it was dropped: its last one
        last_waits = (
            select(WaitingOn.id)
            .where(WaitingOn.item_id.in_(waited))
            .order_by(WaitingOn.item_id, WaitingOn.id.desc())
            .ext(distinct_on(WaitingOn.item_id))
        )
        await session.execute(update(WaitingOn).where(WaitingOn.id.in_(last_waits)).values(closed_at=None))
        await ask_again(session, ids)
        await open_again(session, ids)
        others = len(ids) - 1
        summary = f"Brought back {quoted(item.title)}" + (f", with {items_word(others)} under it" if others else "")
        item = await get_item(session, item.id)
        return Done(summary, view(item), space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        project = await _example_project(session)
        await execute(session, Drop(item_id=project.id), actor=Actor.YOU)
        return cls(item_id=project.id)
