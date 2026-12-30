"""Whose chat a run is of, when it is another agent's of yours (tech §1.20): it reaches what the key's spaces hold alone."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.agent import OfAgent
from jess.db.chat_models import Chat
from jess.db.time_models import Run


async def agent_of_run(session: AsyncSession, run: Run) -> OfAgent | None:
    """The agent whose chat it is a turn of, or the run that started it is. Also when it answers you there."""
    chat_id, key_id = run.chat_id, run.agent_key_id
    if chat_id is None and run.parent_run_id is not None:
        chat_id = (await session.execute(select(Run.chat_id).where(Run.id == run.parent_run_id))).scalar_one()
    if chat_id is not None:
        key_id = (await session.execute(select(Chat.agent_key_id).where(Chat.id == chat_id))).scalar_one_or_none()
    return None if key_id is None else OfAgent(key_id, asks=run.agent_key_id is not None)
