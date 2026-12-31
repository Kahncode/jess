"""Where an import is, in its chat (features §4b): the work under way, and what Jess says of it once it knows what is there."""

import uuid
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.chat_models import Chat, HandedWork
from jess.db.import_models import ImportRow
from jess.db.time_models import Run
from jess.db.user import require_user

_SOURCE = 150


async def begin(session: AsyncSession, row: ImportRow, run_id: UUID, doing: str) -> None:
    """Shown beside the chat while the run works. `doing`: code's words, as the chat's next turns read them."""
    if row.chat_id is None:
        return
    values = {"id": uuid.uuid7(), "user_id": await require_user(session), "chat_id": row.chat_id, "import_id": row.id}
    said = {"title": f"Import from {row.source[:_SOURCE]}", "task": "", "makes": "", "doing": doing}
    await session.execute(insert(HandedWork).values(**values, **said, run_id=run_id))


async def end(session: AsyncSession, run_id: UUID) -> None:
    """Without a word: what a part came to is its card."""
    ended = update(HandedWork).where(HandedWork.run_id == run_id, HandedWork.state != "ended")
    await session.execute(ended.values(state="ended", ended_at=func.clock_timestamp(), doing=None))


async def hold(session: AsyncSession, import_id: UUID) -> UUID | None:
    """The chat's row, before the import's: whoever stops the work of a chat holds it too. None: the chat was deleted."""
    query = select(Chat.id).join(ImportRow, ImportRow.chat_id == Chat.id).where(ImportRow.id == import_id)
    return (await session.execute(query.with_for_update(of=Chat))).scalar_one_or_none()


async def say(session: AsyncSession, chat_id: UUID, run_id: UUID, text: str) -> None:
    """A message of Jess's. Its run read someone else's words, and names what it found by them, so the chat did too."""
    from pydantic_ai.messages import ModelRequest, UserPromptPart  # noqa: PLC0415 - as below

    from jess.agents.history import stored  # noqa: PLC0415 - the agents and the chat use the commands
    from jess.chat.store import add_reply  # noqa: PLC0415
    from jess.outside.markers import marked, new_mark  # noqa: PLC0415

    tainted = (await session.execute(select(Run.tainted).where(Run.id == run_id))).scalar_one()
    said = marked(text, new_mark()) if tainted else text
    steps = [ModelRequest(parts=[UserPromptPart(content=f"[an import, looked at in the background]\n{said}")])]
    await add_reply(session, chat_id, run_id, ended="answer", text=text, steps=stored(steps))


async def last_run(session: AsyncSession, import_id: UUID) -> UUID | None:
    """The last that worked on it."""
    query = select(HandedWork.run_id).where(HandedWork.import_id == import_id).order_by(HandedWork.id.desc()).limit(1)
    return (await session.execute(query)).scalar_one_or_none()
