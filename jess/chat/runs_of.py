"""Every run behind a chat: its turns, the work they handed over, and those that any of these started."""

from typing import Any
from uuid import UUID

from sqlalchemy import CTE, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.db.chat_models import HandedWork, Message
from jess.db.time_models import Run


def runs_behind(chat_id: UUID) -> CTE:
    """
    Each run's `id`, by the run whose reply shows it, `said_by`.

    That is a turn, the last run of work handed over, or the one that prepared a task you do together.

    That one's are also the runs that asked you something before it, whose answers it went on from.
    """
    last = select(HandedWork.run_id).where(HandedWork.chat_id == chat_id)
    prepared = select(Message.run_id).where(Message.chat_id == chat_id, Message.author == "jess")
    replies = select(Run.id.label("said_by"), Run.id.label("id"), Run.resumes_run_id)
    behind = replies.where(or_(Run.chat_id == chat_id, Run.id.in_(last), Run.id.in_(prepared))).cte(
        "behind", recursive=True
    )
    more = aliased(Run)
    before_or_under = or_(more.parent_run_id == behind.c.id, more.id == behind.c.resumes_run_id)
    return behind.union_all(select(behind.c.said_by, more.id, more.resumes_run_id).join(behind, before_or_under))


def of_chat(chat_id: UUID) -> Any:  # noqa: ANN401 - a condition
    """The run is a turn of the chat, or at work it handed over."""
    return or_(Run.chat_id == chat_id, Run.works_for_id == chat_id)


async def live_work(session: AsyncSession, chat_id: UUID) -> list[HandedWork]:
    """What the chat handed over that hasn't reported yet, the oldest first."""
    query = select(HandedWork).where(HandedWork.chat_id == chat_id, HandedWork.state != "ended")
    query = query.order_by(HandedWork.id).execution_options(populate_existing=True)
    return list((await session.execute(query)).scalars())
