"""What you wrote, or an agent of yours, that a card comes from."""

from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.message import AskedIn
from jess.db.agent_models import AgentKeyRow
from jess.db.chat_models import Chat, Message


async def asked_in(session: AsyncSession, run_id: UUID | None, chat_id: UUID | None) -> AskedIn | None:
    """The last message that this run answers. None: it answers none, such as a routine's."""
    if run_id is None or chat_id is None:
        return None
    query = (
        select(Message.text, Message.created_at, Chat.title, AgentKeyRow.name)
        .join(Chat, Chat.id == Message.chat_id)
        .outerjoin(AgentKeyRow, and_(AgentKeyRow.id == Chat.agent_key_id, Message.author == "agent"))
        .where(Message.run_id == run_id, Message.author != "jess")
        .order_by(Message.id.desc())
        .limit(1)
    )
    row = (await session.execute(query)).first()
    if row is None:
        return None
    return AskedIn(chat_id=chat_id, title=row.title, text=row.text, at=row.created_at, agent=row.name)
