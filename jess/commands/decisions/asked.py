"""What you wrote that a card comes from."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.message import AskedIn
from jess.db.chat_models import Chat, Message


async def asked_in(session: AsyncSession, run_id: UUID | None, chat_id: UUID | None) -> AskedIn | None:
    """Your last message that this run answers. None: it answers none, such as a routine's."""
    if run_id is None or chat_id is None:
        return None
    query = (
        select(Message.text, Message.created_at, Chat.title)
        .join(Chat, Chat.id == Message.chat_id)
        .where(Message.run_id == run_id, Message.author == "you")
        .order_by(Message.id.desc())
        .limit(1)
    )
    row = (await session.execute(query)).first()
    return None if row is None else AskedIn(chat_id=chat_id, title=row.title, text=row.text, at=row.created_at)
