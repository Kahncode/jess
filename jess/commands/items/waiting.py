"""
Waiting and setting aside (features §3).

Waiting is a status, never an owner: it comes with who, for what, and when to chase, in `waiting_on`. An item has an
open wait exactly while its status is waiting, which the database checks; nothing here changes the owner, so when the
wait ends it is clear who continues.
"""

import uuid
from datetime import date
from typing import Annotated, Self
from uuid import UUID

from pydantic import StringConstraints
from sqlalchemy import insert, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import (
    OPEN_STATUSES,
    ItemClosedError,
    ItemView,
    Status,
    close_waits,
    get_item,
    quoted,
    view,
)
from jess.commands.items.create import example_item
from jess.commands.layer import Actor, Command, Done, execute
from jess.db.models import Item, WaitingOn
from jess.db.user import require_user

Who = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
What = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


async def _open_item(session: AsyncSession, item_id: UUID) -> Item:
    item = await get_item(session, item_id)
    if item.status not in OPEN_STATUSES:
        raise ItemClosedError(item.title)
    return item


class SetWaiting(Command[ItemView]):
    """Wait on someone for something, and chase on a date. Already waiting: the wait changes."""

    command = "items.wait"
    item_id: UUID
    who: Who
    what: What
    chase_on: date

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        item = await _open_item(session, self.item_id)
        wait = {"who": self.who, "what": self.what, "chase_on": self.chase_on}
        if item.status == Status.WAITING:
            open_wait = update(WaitingOn).where(WaitingOn.item_id == item.id, WaitingOn.closed_at.is_(None))
            await session.execute(open_wait.values(**wait))
        else:
            values = {"id": uuid.uuid7(), "user_id": await require_user(session), "item_id": item.id, **wait}
            await session.execute(insert(WaitingOn).values(**values))
            await session.execute(update(Item).where(Item.id == item.id).values(status=Status.WAITING))
        item = await get_item(session, item.id)
        return Done(f"Waiting on {self.who} for {quoted(item.title)}", view(item), space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, "Clean the cellar")
        return cls(item_id=item.id, who="Mr. Example", what="Access to the cellar", chase_on=date(2027, 1, 8))


class SetAside(Command[ItemView]):
    """Set an open item aside: paused, until its status changes again. A wait ends."""

    command = "items.set_aside"
    item_id: UUID

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        item = await _open_item(session, self.item_id)
        if item.status == Status.WAITING:
            await close_waits(session, [item.id])
        await session.execute(update(Item).where(Item.id == item.id).values(status=Status.PAUSED))
        item = await get_item(session, item.id)
        return Done(f"Set aside {quoted(item.title)}", view(item), space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, "Learn the cello")
        await execute(
            session,
            SetWaiting(item_id=item.id, who="A teacher", what="A slot", chase_on=date(2027, 1, 8)),
            actor=Actor.YOU,
        )
        return cls(item_id=item.id)
