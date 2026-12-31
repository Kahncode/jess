"""
The chat of the interview about how you write (features §14, D145), opened once your sent emails were read.

As a part of a routine, it opens with its name as if you had said it, so that Jess speaks first: those aren't words you
wrote. Left halfway, it is the same chat you come back to.
"""

from uuid import UUID, uuid7

from pydantic import BaseModel
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.chat.store import add_message, lock_chat, open_turn, turn_at_work
from jess.commands.writing.interviews import InterviewView, begin_interview, read_interview
from jess.db.chat_models import Chat
from jess.db.user import require_user
from jess.db.writing_models import WritingInterview

TITLE = "How you write"


class InterviewChat(BaseModel):
    interview: InterviewView
    # The turn at work, or the first, whose words come by `GET /api/runs/{id}/events`. None: it is your turn, or your
    # emails are being read
    run_id: UUID | None


async def open_interview(session: AsyncSession) -> InterviewChat:
    """Begin it, or go on: its chat opens as soon as there is nothing left to read."""
    begun = await begin_interview(session)
    if begun.chat_id is not None:
        return InterviewChat(interview=begun, run_id=await turn_at_work(session, begun.chat_id))
    if begun.state == "reading":
        return InterviewChat(interview=begun, run_id=None)
    chat_id = uuid7()
    session.add(Chat(id=chat_id, user_id=await require_user(session), title=TITLE))
    await session.flush()
    await session.execute(update(WritingInterview).where(WritingInterview.id == begun.id).values(chat_id=chat_id))
    await add_message(session, chat_id, TITLE, own_words="")
    run_id = await open_turn(session, await lock_chat(session, chat_id))
    opened = await read_interview(session)
    assert opened is not None  # noqa: S101 - just begun
    return InterviewChat(interview=opened, run_id=run_id)
