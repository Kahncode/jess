"""An agent at work on an item (tech §1.20): its note there, with a link and an end, after which it lapses."""

import uuid
from datetime import datetime, timedelta
from typing import Annotated, Self
from uuid import UUID

from pydantic import AwareDatetime, StringConstraints
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.agent_keys.keys import example_key
from jess.commands.items.at_work import AgentAtWork, AgentAtWorkError, at_work
from jess.commands.items.common import OPEN_STATUSES, ItemClosedError, get_item, quoted
from jess.commands.items.create import example_item
from jess.commands.layer import Actor, AgentsRight, Command, Done, execute
from jess.commands.series import clock
from jess.db.agent_models import AgentNote
from jess.db.user import require_user

Link = Annotated[str, StringConstraints(max_length=2000, pattern=r"^https?://[^\s\x00-\x1f]+$")]
LONGEST = timedelta(days=7)


class NoteWork(Command[AgentAtWork]):
    """It is at work on it until then. Again: from now on, with this link and this end."""

    command = "agents.note_work"
    agents_right = AgentsRight.UPDATE
    item_id: UUID
    key_id: UUID
    link: Link | None = None
    until: AwareDatetime

    async def apply(self, session: AsyncSession) -> Done[AgentAtWork]:
        # Locked: of two agents that start at once, the second finds the first
        item = await get_item(session, self.item_id, lock=True)
        if item.status not in OPEN_STATUSES:
            raise ItemClosedError(item)
        there = (await at_work(session, [item.id])).get(item.id)
        if there is not None and there.key_id != self.key_id:
            raise AgentAtWorkError(item, there)
        values = {"key_id": self.key_id, "link": self.link, "until": self.until, "created_at": clock.now()}
        new = insert(AgentNote).values(id=uuid.uuid7(), user_id=await require_user(session), item_id=item.id, **values)
        await session.execute(new.on_conflict_do_update(index_elements=[AgentNote.item_id], set_=values))
        noted = (await at_work(session, [item.id]))[item.id]
        return Done(f"Working on {quoted(item.title)}", noted, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, "Fix the invoice export")
        key = await example_key(session, space_ids=(item.space_id,))
        return cls(item_id=item.id, key_id=key.id, link="https://example.com/pull/12", until=_tomorrow())


class StopWork(Command[None]):
    command = "agents.stop_work"
    agents_right = AgentsRight.UPDATE
    item_id: UUID
    key_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        item = await get_item(session, self.item_id)
        its = (AgentNote.item_id == item.id, AgentNote.key_id == self.key_id)
        await session.execute(delete(AgentNote).where(*its))
        return Done(f"Stopped working on {quoted(item.title)}", None, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        noted = await NoteWork.example(session)
        await execute(session, noted, actor=Actor.JESS)
        return cls(item_id=noted.item_id, key_id=noted.key_id)


def _tomorrow() -> datetime:
    return clock.now() + timedelta(days=1)
