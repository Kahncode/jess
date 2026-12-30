"""
Whether you asked for the same task before, and how to keep it (D170): one typed answer of a cheap model, with no tool.

It reads your own words alone, both times, and the names of the steps. So nothing someone else wrote can raise a
question. An answer that can't be had is no offer: the next time you ask is as good.
"""

from collections.abc import Sequence
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints
from pydantic_ai.models import Model
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.layer import Actor, execute
from jess.commands.models.roles import Role
from jess.commands.repeats.offer import offer
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.learned_models import AskedTask
from jess.db.user import require_user
from jess.settings import get_settings

PROMPT = "same-task"
_ANOTHER = Outcome(result=RunResult.SILENT, output="It is another task")


class Form(StrEnum):
    SCRIPT = "script"
    SCRIPT_WITH_SKILL = "script_with_skill"
    SKILL = "skill"
    # The same, but nothing in how it is done would serve again
    NOTHING = "nothing"


_Words = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class Judged(BaseModel):
    model_config = ConfigDict(extra="forbid")
    same: bool
    form: Form
    # In plain words, for the user: what it would do each time, then one example of now and of then
    different: _Words | None
    before: _Words | None
    after: _Words | None


class Asked(BaseModel):
    """One time you asked."""

    said: str
    steps: list[str]


class Two(BaseModel):
    before: Asked
    now: Asked


def problem(said: Judged) -> str | None:
    kept = said.same and said.form is not Form.NOTHING
    if kept and None in (said.different, said.before, said.after):
        return "For the same task with something to keep, fill in `different`, `before` and `after`"
    return None


async def judge(model: Model, assistant: str, two: Two) -> Judged:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415

    return await structured(model, prompt(PROMPT, assistant), two.model_dump_json(), Judged, problem)


async def queue_look(session: AsyncSession, before: Sequence[UUID], now: UUID) -> None:
    """`before`: those that look like it, the nearest first."""
    state = {"before": [str(each) for each in before], "now": str(now)}
    await queue_run(session, look, NewRun(RunKind.MODEL, "background", state=state))


@agent_job(name="chats.same_task")
async def look(held: HeldRun) -> Outcome:
    from jess.ai.client import ModelCalls  # noqa: PLC0415 - as above
    from jess.ai.failures import ModelCallError  # noqa: PLC0415

    state = held.state or {}
    async with held.record.transaction() as session:
        now = await session.get(AskedTask, UUID(state["now"]))
        found = [await session.get(AskedTask, UUID(each)) for each in state["before"]]
        user, name = await require_user(session), await assistant_name(session, get_settings().data.root)
        before = [each for each in found if each]
        if now is None or not before:
            return Outcome(result=RunResult.SILENT, output="A chat it is about was deleted")
        twos = [(each.id, Two(before=_asked(each), now=_asked(now))) for each in before]
    try:
        model = await ModelCalls(held.record.database, held.client).model(
            user, Purpose(Role.CLASSIFIER, run_id=held.id)
        )
        for before_id, two in twos:
            said = await judge(model, name, two)
            if said.same:
                return await _settled(held, before_id, UUID(state["now"]), said)
    except ModelCallError as error:
        return Outcome(result=RunResult.FAILED, output=str(error))
    return _ANOTHER


async def _settled(held: HeldRun, before_id: UUID, now_id: UUID, said: Judged) -> Outcome:
    async with held.work(frozenset({RaiseDecision.command})).transaction() as session:
        return await _settle(session, before_id, now_id, said)


def _asked(row: AskedTask) -> Asked:
    return Asked(said=row.said, steps=row.steps)


async def _settle(session: AsyncSession, before_id: UUID, now_id: UUID, said: Judged) -> Outcome:
    before, now = [await session.get(AskedTask, each, with_for_update=True) for each in (before_id, now_id)]
    if before is None or now is None:
        return _ANOTHER
    query = select(AskedTask.id).where(AskedTask.task_id == before.task_id, AskedTask.settled)
    asked_already = (await session.execute(query.limit(1))).first() is not None
    of_task = AskedTask.task_id.in_((before.task_id, now.task_id))
    await session.execute(update(AskedTask).where(of_task).values(task_id=before.task_id, settled=True))
    if asked_already or said.form is Form.NOTHING:
        return Outcome(result=RunResult.SILENT, output="The same task, with nothing to offer")
    card = offer(
        now.chat_id,
        now.task_id,
        form=said.form,
        since=before.created_at,
        said=(str(said.different), str(said.before), str(said.after)),
    )
    await execute(session, card, actor=Actor.JESS)
    return Outcome(result=RunResult.NEEDS_YOU, output="Offered to keep how a task is done")
