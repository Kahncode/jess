"""
An agent's job outside a chat (tech §1.8): a routine's, or Jess's own work.

    @agent_job(name="quotes.compare")
    async def compare(held: HeldRun) -> Outcome | Parked:
        task = AgentTask(Role.RESEARCH, prompt("compare", "Jess"), "Compare the quotes", Compared, to_outcome)
        return await in_background(held, task)

When it asks you something it ends, so it holds no worker, and your answer starts a run of the same job, which goes on
from there, with the same stable part: what the task says, how to work with you, the indexes of the scripts and the skills,
then the core facts. Its calls are never typed ones: at a limit, it stops (D99).
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel

from jess.agents.history import restored, stored
from jess.agents.loop import AgentLoop, Waiting
from jess.ai.client import ModelCalls
from jess.ai.failures import ModelCallError
from jess.commands.agreement.texts import how_to_work
from jess.commands.brain.core import core_facts
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.views import item_space
from jess.commands.library.listing import script_index, spaces_of
from jess.commands.models.roles import Role
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.parking import Parked
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.skills.listing import skill_index
from jess.tools.loaded import CORE_LOADED, Loaded, record_sources


@dataclass(frozen=True)
class AgentTask[T: BaseModel]:
    role: Role
    # The stable part of its prompt, before how to work with you
    stable: str
    text: str
    output: type[T]
    # How the run ended, from what the model answered
    outcome: Callable[[T], Outcome]
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))


async def in_background[T: BaseModel](held: HeldRun, task: AgentTask[T]) -> Outcome | Parked:
    user_id = held.record.user_id
    assert user_id is not None  # noqa: S101 - a run is someone's
    try:
        ended = await _run(held, task, user_id)
    except ModelCallError as error:
        return Outcome(result=RunResult.FAILED, output=f"Stopped: {error}")
    return ended if isinstance(ended, Parked) else task.outcome(ended)


async def _run[T: BaseModel](held: HeldRun, task: AgentTask[T], user_id: UUID) -> T | Parked:
    purpose = Purpose(task.role, item_id=held.item_id, routine=held.routine, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(user_id, purpose)
    stable = await _stable(held, task.stable) if held.state is None else held.state["stable"]
    loop = AgentLoop(held, model, stable, task.output, clock=task.clock)
    if held.state is None:
        ended = await loop.run(task.text)
    else:
        asked = Waiting(held.state["call_id"], held.id, "", held.state["others"])
        ended = await loop.run(None, restored(held.state["history"]), asked.results(held.state["answer"]))
    if not isinstance(ended, Waiting):
        return ended
    state = {"stable": stable, "history": stored(loop.messages), "call_id": ended.call_id, "others": ended.others}
    return Parked(ended.title, state)


async def _stable(held: HeldRun, told: str) -> str:
    async with held.record.transaction() as session:
        working = await how_to_work(session, await item_space(session, held.item_id))
        if core := await core_facts(session):
            await record_sources(session, held.id, Loaded(pages=CORE_LOADED))
        scripts = skills = None
        spaces = await spaces_of(session, item_id=held.item_id, chat_id=held.chat_id)
        if "scripts_run" in held.grants:
            scripts = await script_index(session, spaces)
        if "skills_read" in held.grants:
            skills = await skill_index(session, spaces, datetime.now(UTC))
    return "\n\n".join(each for each in (told, working, scripts, skills, core) if each)
