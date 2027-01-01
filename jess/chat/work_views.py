"""Work a chat handed over, as the app shows it: where it is, what it asks, and what it makes."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.chat.runs_of import live_work, runs_behind
from jess.chat.together import together_of
from jess.commands.decisions.views import DecisionView, read_decision
from jess.commands.runs.questions import open_question_of
from jess.db.chat_models import HandedWork
from jess.db.time_models import Run


class WorkView(BaseModel):
    """Stopped by `POST /api/chats/{chat_id}/work/{id}/stop`."""

    id: UUID
    title: str
    # `waiting`: for the answer to a question or an approval
    state: Literal["working", "waiting"]
    # What it is at, in a line. While it waits for a yes, what it has so far, as Markdown. None: it just started
    doing: str | None
    since: datetime
    question: DecisionView | None


class Made(BaseModel):
    """What it makes, beside the chat."""

    # "The comparison"
    name: str
    # Markdown, with headings and tables
    text: str
    # There is more to come
    so_far: bool


async def read_work(session: AsyncSession, chat_id: UUID) -> list[WorkView]:
    views = []
    for each in await live_work(session, chat_id):
        card = await open_question_of(session, each.run_id)
        said = {"id": each.id, "title": each.title, "state": each.state, "doing": each.doing, "since": each.created_at}
        question = None if card is None else await read_decision(session, card)
        views.append(WorkView.model_validate(said | {"question": question}))
    return views


async def read_made(session: AsyncSession, chat_id: UUID) -> Made | None:
    """The last work's alone: what an earlier one made is no longer what the chat is about."""
    query = select(HandedWork).where(HandedWork.chat_id == chat_id, HandedWork.import_id.is_(None))
    query = query.order_by(HandedWork.id.desc()).limit(1)
    last = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
    if last is None or last.made is None:
        row = await together_of(session, chat_id)
        return Made(name=row.makes, text=row.made, so_far=False) if row and row.makes and row.made else None
    return Made(name=last.makes, text=last.made, so_far=last.state != "ended")


async def lasted(session: AsyncSession, chat_id: UUID) -> dict[UUID, float]:
    """How long each reply took, in seconds: for work that waited for you, without that."""
    behind = runs_behind(chat_id)
    took = func.sum(func.extract("epoch", Run.finished_at - Run.started_at))
    query = select(behind.c.said_by, took).join(Run, Run.id == behind.c.id)
    query = query.where(Run.parent_run_id.is_(None), Run.finished_at.is_not(None)).group_by(behind.c.said_by)
    return {row[0]: float(row[1]) for row in (await session.execute(query)).all()}
