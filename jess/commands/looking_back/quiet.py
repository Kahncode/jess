"""
When work is looked back on: once it was quiet for a while, once for each chat, or for each run outside one (D164).

`after_run` is in the transaction that ends a run. It queues a job only when there is something to learn already, and
the job looks again: a chat that went on since waits for its own last turn's. `after_undo` is the same for what you undo,
which is only possible once its run ended.
"""

from collections.abc import Collection, Sequence
from datetime import timedelta
from typing import Literal
from uuid import UUID, uuid7

from sqlalchemy import ColumnElement, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.looking_back.lesson import look_back
from jess.commands.looking_back.signs import has_something
from jess.commands.runs.agents import queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind
from jess.commands.runs.registry import RunResult
from jess.commands.settings import read_settings
from jess.db.chat_models import Chat
from jess.db.learned_models import LookBack
from jess.db.time_models import Run
from jess.db.user import require_user
from jess.jobs import Priority, defer_at, job

QUIET = timedelta(minutes=30)
# A run that may write what it learns: no sub-run, no interview, none of another agent's
_WRITES = frozenset({"scripts_write", "skills_write"})


async def after_run(session: AsyncSession, held: HeldRun, result: RunResult) -> None:
    if held.kind is not RunKind.AGENT or held.is_sub_run or result is RunResult.NEEDS_YOU:
        return
    await _queue(session, held.id, held.chat_id, held.grants)


async def after_undo(session: AsyncSession, change_set_id: UUID) -> None:
    """In the transaction that undoes it for you. Nothing when no run that is looked back on wrote it."""
    query = select(Run.id, Run.chat_id, Run.grants).where(
        Run.change_set_id == change_set_id, Run.kind == RunKind.AGENT, Run.parent_run_id.is_(None)
    )
    # Those that went on from your answer write to the same one: the last is where it ended
    if (run := (await session.execute(query.order_by(Run.id.desc()).limit(1))).one_or_none()) is not None:
        await _queue(session, run.id, run.chat_id, run.grants)


async def _queue(session: AsyncSession, run_id: UUID, chat_id: UUID | None, grants: Collection[str]) -> None:
    if not {*grants} >= _WRITES or not (await read_settings(session)).looks_back:
        return
    of: Literal["chat", "run"] = "run" if chat_id is None else "chat"
    about = chat_id or run_id
    if await _looked_at(session, of, about) or not await has_something(session, await runs_of(session, of, about)):
        return
    await defer_at(session, await database_now(session) + QUIET, once_quiet, of=of, about=str(about))


async def runs_of(session: AsyncSession, of: str, about: UUID) -> Sequence[UUID]:
    """Oldest first."""
    which = Run.chat_id == about if of == "chat" else Run.id == about
    return (
        (await session.execute(select(Run.id).where(which, Run.kind == RunKind.AGENT).order_by(Run.id))).scalars().all()
    )


async def _looked_at(session: AsyncSession, of: str, about: UUID) -> bool:
    which: ColumnElement[bool] = LookBack.chat_id == about if of == "chat" else LookBack.run_id == about
    return (await session.execute(select(LookBack.id).where(which).limit(1))).first() is not None


@job(name="runs.once_quiet", priority=Priority.BACKGROUND)
async def once_quiet(session: AsyncSession, of: str, about: str) -> None:
    about_id = UUID(about)
    if not (await read_settings(session)).looks_back or await _looked_at(session, of, about_id):
        return
    if of == "chat" and await session.get(Chat, about_id, with_for_update=True) is None:
        # You deleted it
        return
    runs = await runs_of(session, of, about_id)
    query = select(Run.finished_at, Run.tainted, Run.status).where(Run.id.in_(runs))
    ended = (await session.execute(query)).all()
    since = await database_now(session) - QUIET
    if any(each.status == "running" or each.finished_at is None or each.finished_at > since for each in ended):
        return
    if not runs or not await has_something(session, runs):
        # Undone meanwhile, or taken back
        return
    chat = await session.get(Chat, about_id) if of == "chat" else None
    tainted = any(each.tainted for each in ended) or (chat is not None and chat.tainted)
    values = {"id": uuid7(), "user_id": await require_user(session), "run_id": runs[-1]}
    await session.execute(insert(LookBack).values(chat_id=chat.id if chat else None, **values))
    state = {"runs": [str(each) for each in runs], "chat_id": str(chat.id) if chat else None}
    await queue_run(session, look_back, NewRun(RunKind.MODEL, "background", state=state, tainted=tainted))
