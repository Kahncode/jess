"""
An item's update log (features §3, tech §2.2): append-only history of status changes, notes and comments.

Status changes are written by the database as the status changes. Notes and comments are written here, each with a
change set for Activity that has no changes: history is never undone, as Activity itself isn't.
"""

from datetime import datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, StringConstraints
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Status, get_item, quoted
from jess.commands.layer import Actor, Executed, record_entry
from jess.db.fencing import fence_of
from jess.db.models import ItemEvent

EntryText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)]


class EntryKind(StrEnum):
    STATUS = "status"
    NOTE = "note"
    COMMENT = "comment"


class EventView(BaseModel):
    id: UUID
    kind: EntryKind
    actor: Actor
    change_set_id: UUID
    from_status: Status | None
    to_status: Status | None
    text: str | None
    created_at: datetime


_WORDS = {EntryKind.NOTE: "Noted on", EntryKind.COMMENT: "Commented on"}


async def write_to_log(
    session: AsyncSession, item_id: UUID, kind: EntryKind, text: str, *, actor: Actor
) -> Executed[EventView]:
    """Add a note (progress) or a comment (the shared log between you and Jess) to an item's update log."""
    if kind == EntryKind.STATUS:
        msg = "Status changes are logged by the database"
        raise ValueError(msg)
    item = await get_item(session, item_id)
    change_set_id = await record_entry(
        session, actor=actor, summary=f"{_WORDS[kind]} {quoted(item.title)}", space_id=item.space_id
    )
    values = {"user_id": item.user_id, "item_id": item.id, "kind": kind, "actor": actor, "change_set_id": change_set_id}
    fence = fence_of(session)
    values |= {"run_id": fence.run_id if fence else None}
    event = (await session.execute(insert(ItemEvent).values(**values, text=text).returning(ItemEvent))).scalar_one()
    return Executed(change_set_id, EventView.model_validate(event, from_attributes=True))
