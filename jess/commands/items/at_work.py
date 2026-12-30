"""Another agent of yours at work on an item, as it said (features §18b): shown, until it lapses, and left to it."""

from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import QuotesItemError, get_item, quoted
from jess.commands.series import clock
from jess.db.agent_models import AgentKeyRow, AgentNote
from jess.db.models import Item


class AgentAtWork(BaseModel):
    key_id: UUID
    # As you named its key
    name: str
    # Where its work is, as it wrote it
    link: str | None
    until: datetime


class AgentAtWorkError(QuotesItemError):
    code = "agent_at_work"

    def __init__(self, item: Item, working: AgentAtWork) -> None:
        super().__init__(item, f"{working.name} is working on {quoted(item.title)}")


async def at_work(session: AsyncSession, item_ids: Collection[UUID]) -> dict[UUID, AgentAtWork]:
    query = (
        select(AgentNote, AgentKeyRow.name)
        .join(AgentKeyRow, AgentKeyRow.id == AgentNote.key_id)
        .where(AgentNote.item_id.in_(item_ids), AgentNote.until > clock.now(), AgentKeyRow.removed_at.is_(None))
    )
    return {
        note.item_id: AgentAtWork(key_id=note.key_id, name=name, link=note.link, until=note.until)
        for note, name in await session.execute(query)
    }


async def leave_to_agents(session: AsyncSession, item_ids: Collection[UUID]) -> None:
    """Refuse to take work that another agent of yours is on."""
    for item_id, working in (await at_work(session, item_ids)).items():
        raise AgentAtWorkError(await get_item(session, item_id), working)
