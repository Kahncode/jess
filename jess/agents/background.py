"""
An agent's job outside a chat (tech §1.8): a routine's, or Jess's own work.

    @agent_job(name="quotes.compare")
    async def compare(held: HeldRun) -> Outcome | Parked:
        task = AgentTask(Role.RESEARCH, prompt("compare", "Jess"), "Compare the quotes", Compared, to_outcome)
        return await in_background(held, task)

When it asks you something it ends, so it holds no worker, and your answer starts a run of the same job, which goes on
from there, with the same stable part: what the task says, how to work with you, the indexes of the scripts and the skills,
then the core facts. Its calls are never typed ones: at a limit, it stops (D99). When every model it could use rests, it
ends in the same way, and goes on once the first is back.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel
from pydantic_ai.messages import ModelMessage, ModelResponse

from jess.agents.history import restored, settled, stored
from jess.agents.loop import AgentLoop, Waiting, Watcher
from jess.ai.client import ModelCalls
from jess.ai.failures import ModelCallError, ModelsRestError, OverLimitError
from jess.commands.agreement.texts import how_to_work
from jess.commands.brain.core import core_facts
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.views import item_space
from jess.commands.library.listing import script_index, spaces_of
from jess.commands.models.picks import Pick
from jess.commands.models.roles import Role
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.parking import Parked
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.skills.listing import skill_index
from jess.db.plain import plain
from jess.tools.loaded import CORE_LOADED, Loaded, record_sources

_AFTER_REST = "[your models were at their limit, and one is back]\nGo on from where you were. What is done stays done."
_AFTER_LIMIT = (
    "[a spending limit stopped you, and there is room again]\nGo on from where you were. What is done stays done."
)


@dataclass(frozen=True)
class AgentTask[T: BaseModel]:
    role: Role
    # The stable part of its prompt, before how to work with you
    stable: str
    text: str
    output: type[T]
    # How the run ended, from what the model answered
    outcome: Callable[[T], Outcome]
    # Its own model, tried before those of its role
    model: Pick | None = None
    # What follows what it says between its steps
    watcher: Watcher = field(default_factory=Watcher)
    # Given its answer, what of the user's it still waits for, in a line: it ends there too, and `go_on_from` gives it
    # what came of that as `told`
    waits: Callable[[T], Awaitable[str | None]] | None = None
    # What is wrong with an answer that fits the type, in words for the model, which gives it again once
    problem: Callable[[T], str | None] = lambda _: None
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    # It waits for its models when they all rest. Otherwise that fails it, for what has its own way to try again
    parks: bool = True


async def in_background[T: BaseModel](held: HeldRun, task: AgentTask[T]) -> Outcome | Parked:
    try:
        ended = await attempt(held, task)
    except ModelCallError as error:
        return Outcome(result=RunResult.FAILED, output=f"Stopped: {error}")
    return ended if isinstance(ended, Parked) else task.outcome(ended)


async def attempt[T: BaseModel](held: HeldRun, task: AgentTask[T]) -> T | Parked:
    """
    Its answer, or what it waits for. Raises `ModelCallError` when no model gave one, or a limit stopped it.

    One that a limit stopped has in `held.state` where it was by then, for `go_on_from` once its job is named in it. None:
    no model had answered yet, so it did nothing.
    """
    user_id = held.record.user_id
    assert user_id is not None  # noqa: S101 - a run is someone's
    purpose = Purpose(task.role, item_id=held.item_id, routine=held.routine, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(user_id, purpose, first=task.model)
    stable = await _stable(held, task.stable) if held.state is None else held.state["stable"]
    loop = AgentLoop(held, model, stable, task.output, watcher=task.watcher, clock=task.clock, problem=task.problem)
    try:
        ended = await _loop(held, loop, task.text)
    except OverLimitError:
        held.state = _where(held, loop, stable, _AFTER_LIMIT)
        raise
    except ModelsRestError as error:
        if not task.parks:
            raise
        fresh = {"stable": stable, "history": [], "told": task.text}
        return Parked(str(error), _where(held, loop, stable, _AFTER_REST) or fresh, error.until)
    state: dict[str, Any] = {"stable": stable, "history": stored(loop.messages)}
    if not isinstance(ended, Waiting):
        title = None if task.waits is None else await task.waits(ended)
        return ended if title is None else Parked(title, state)
    state |= {"call_id": ended.call_id, "others": ended.others}
    state["script"] = plain(ended.script)
    return Parked(ended.title, state)


def _where(held: HeldRun, loop: AgentLoop[Any], stable: str, told: str) -> dict[str, Any] | None:
    """Where it was when something stopped it, for the run that goes on. None: it did nothing."""
    if not _got_further(held, loop.messages):
        return held.state
    return {"stable": stable, "history": stored(settled(loop.messages)), "told": told}


def _got_further(held: HeldRun, messages: list[ModelMessage]) -> bool:
    """Whether anything was exchanged since it started. If not, what it was given is still to be given."""
    if held.state is None:
        return any(isinstance(each, ModelResponse) for each in messages)
    return stored(messages) not in ([], held.state["history"])


async def _loop[T: BaseModel](held: HeldRun, loop: AgentLoop[T], text: str) -> T | Waiting:
    """From its start, or from where the run before it was."""
    if held.state is None:
        return await loop.run(text)
    history = restored(held.state["history"])
    if "told" in held.state:
        return await loop.run(held.state["told"], history)
    if "call_id" not in held.state:
        # Asked with its answer, not with a tool
        answer = held.state["answer"]
        return await loop.run(f"[the user's answer]\n{answer['answer'] or answer['detail']}", history)
    asked = Waiting(held.state["call_id"], held.id, "", held.state["others"], held.state["script"])
    return await loop.go_on(asked, held.state["answer"], history)


async def _stable(held: HeldRun, told: str) -> str:
    async with held.record.transaction() as session:
        working = await how_to_work(session, await item_space(session, held.item_id))
        if core := await core_facts(session):
            await record_sources(session, held.id, Loaded(pages=CORE_LOADED))
        scripts = skills = None
        spaces = await spaces_of(session, item_id=held.item_id, chat_id=held.about_chat_id)
        if "scripts_run" in held.grants:
            scripts = await script_index(session, spaces)
        if "skills_read" in held.grants:
            skills = await skill_index(session, spaces, datetime.now(UTC))
    return "\n\n".join(each for each in (told, working, scripts, skills, core) if each)
