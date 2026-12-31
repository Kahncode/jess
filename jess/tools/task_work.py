"""The tool of a chat that puts Jess to work on a task (features §9): one of its own, or one of the user's to prepare."""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.in_runs import NotSaidError, find_said, run_at_work
from jess.commands.item_work.commands import StartWork
from jess.commands.items.common import ItemView
from jess.commands.items.log import EntryKind, write_to_log
from jess.commands.layer import Actor
from jess.db.item_work_models import ItemWork
from jess.db.skill_models import SkillUse
from jess.tools.registry import CHAT_ONLY, Call, Result, tool

_SAID_LENGTH = 2_000


class WorkOnTask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: UUID
    # What to do, with every detail from this conversation the task doesn't say. Null: the task says all
    do: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4_000)] | None = None
    # The user's words that ask for it, or that say what is wrong, exactly as they wrote them in this conversation
    said: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2_000)]
    # They say that what you made on this task isn't right
    not_right: bool = False


@tool(
    "task_work",
    "Work on a task in the background, when the user asks for it here: one of theirs, to prepare something on it without"
    " finishing it, or one of yours, to start it again. With `not_right`, the user said that the result on it is wrong:"
    " it starts again with their words. The result comes on the task. A task given to you starts by itself: never call"
    " this for it. Never for a task with an agent_at_work: that agent has it.",
    WorkOnTask,
    given_to=CHAT_ONLY,
    answers=ItemView,
    commands=(StartWork,),
)
async def work_on(call: Call, wanted: WorkOnTask) -> Result:
    async with call.transaction() as session:
        run = await run_at_work(session)
        found = None if run is None else await find_said(session, run, wanted.said)
        if found is None:
            raise NotSaidError
        said = found.sentences[:_SAID_LENGTH]
        if wanted.not_right:
            await _note_correction(session, wanted.item_id, said)
    done = await call.execute(StartWork(item_id=wanted.item_id, asked=wanted.do, said=said, not_right=wanted.not_right))
    return Result(done.summary or "", done.value)


async def _note_correction(session: AsyncSession, item_id: UUID, said: str) -> None:
    """In the task's log, and on the skills its last run followed: what they gave was wrong."""
    await write_to_log(session, item_id, EntryKind.COMMENT, said, actor=Actor.YOU)
    last = select(ItemWork.run_id).where(ItemWork.item_id == item_id).order_by(ItemWork.id.desc()).limit(1)
    await session.execute(update(SkillUse).where(SkillUse.run_id == last.scalar_subquery()).values(corrected=said))
