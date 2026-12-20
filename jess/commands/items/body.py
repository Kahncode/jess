"""
An item's body: the current truth about it, rewritten over time (features §3, tech §2.2).

A save names the revision it started from. When that is no longer the current one, someone saved in between: the save
is refused, and both versions are given back. Never merged.
"""

from typing import Any, Self
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Body, ItemView, get_item, new_revision, quoted, view
from jess.commands.items.create import example_item
from jess.commands.layer import Command, CommandError, Done
from jess.db.models import Item


class BodyChangedError(CommandError):
    """The body changed since the save started: nothing was saved. Both versions come back."""

    code = "body_changed"

    def __init__(self, yours: str, current: str, current_revision_id: UUID | None) -> None:
        super().__init__("The notes changed while you were writing: yours aren't saved")
        self.yours, self.current, self.current_revision_id = yours, current, current_revision_id

    def details(self) -> dict[str, Any]:
        current_id = None if self.current_revision_id is None else str(self.current_revision_id)
        return {"yours": self.yours, "current": {"body": self.current, "revision_id": current_id}}


class SaveBody(Command[ItemView]):
    """Save the body, started from `base_revision_id`: None when it started from a body never saved."""

    command = "items.save_body"
    item_id: UUID
    body: Body
    base_revision_id: UUID | None

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        # Locked: of two saves from the same revision, the second finds it is no longer current
        item = await get_item(session, self.item_id, lock=True)
        if item.body_revision_id != self.base_revision_id:
            raise BodyChangedError(self.body, item.body, item.body_revision_id)
        if self.body != item.body:
            revision_id = await new_revision(session, item.id, self.body)
            await session.execute(
                update(Item).where(Item.id == item.id).values(body=self.body, body_revision_id=revision_id)
            )
            item = await get_item(session, item.id)
        return Done(f"Changed the notes of {quoted(item.title)}", view(item), space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, body="First notes.")
        return cls(item_id=item.id, body="Better notes.", base_revision_id=item.body_revision_id)
