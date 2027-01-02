"""
Running one tool call (tech §1.4): the second check, which refuses anything outside the run's grant.

Every call is recorded in `tool_calls`, before it runs and once it ended, and in the run's events. What its answer holds
of yours is in `run_sources` before the model gets it. A call that is refused or fails is an answer too: the model reads
why, and goes on. Only a stopped run ends: `RunStoppedError`, or its job cancelled under it.
"""

import asyncio
import uuid
from collections.abc import Callable, Collection, Iterator
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import func, insert, update

from jess.commands.effects.requesting import RequestEffect
from jess.commands.injection.origins import outside_items
from jess.commands.layer import CommandError
from jess.commands.refused import AskedYouError
from jess.commands.runs.events import add_event
from jess.commands.runs.leases import HeldRun
from jess.commands.skills.relying import ready_for_effects
from jess.db.fencing import RunStoppedError
from jess.db.pause import JessIsUpdatingError
from jess.db.plain import plain
from jess.db.run_models import ToolCall
from jess.db.user import require_user
from jess.outside.gate import Gate
from jess.outside.markers import unmarked
from jess.outside.sources import Quoted
from jess.tools.loaded import Loaded, loaded_in, loaded_in_refusal, record_sources
from jess.tools.registry import SUB_RUNS, TOOLS, Call, Result, Stopped, Tool
from jess.tools.services import service_tool

_NAME_LENGTH, _SAID_LENGTH = 100, 500
type Status = Literal["done", "refused", "failed"]


@dataclass(frozen=True)
class Answered:
    """What the model gets back: the tool's content, or the code and the words of what stopped it."""

    status: Status
    content: dict[str, Any]
    # A script that waits for your answer: `go_on` gives it
    stopped: Stopped | None = None


@dataclass(frozen=True)
class _Ended:
    status: Status
    # The result in a few words, or the refusal's code
    said: str
    content: dict[str, Any]
    loaded: Loaded | None = None
    decision_id: UUID | None = None
    opens: str | None = None
    output: str | None = None
    stopped: Stopped | None = None


async def call_tool(  # noqa: PLR0913 - a call's parts
    held: HeldRun,
    name: str,
    arguments: dict[str, Any],
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    gate: Gate | None = None,
    *,
    only: Collection[str] | None = None,
    goes_on: dict[str, Any] | None = None,
) -> Answered:
    """
    Run the tool a model asked for, with the arguments it gave.

    `gate`: what words from outside go through in its answer, for a turn whose checks no spending limit stops. `only`:
    the tools a script declared, for a call of its own: the run's grants still hold. `goes_on`: for a script that asked
    you something, where it was with your answer.
    """
    # As PostgreSQL can keep them
    name, arguments = plain(name)[:_NAME_LENGTH], unmarked(plain(arguments))
    call_id = await _started(held, name, arguments)
    may = only is None or name in only
    call = Call(held, frozenset(), clock, gate or Gate(held), goes_on)
    try:
        ended = await _run(call, name, arguments) if may else _NOT_DECLARED
    except RunStoppedError, asyncio.CancelledError:
        # Stop cancels the run's job too
        await _record_end(held, call_id, name, _Ended("refused", "run_stopped", {}))
        raise
    except Exception as error:
        await _record_end(held, call_id, name, _Ended("failed", type(error).__name__, {}))
        raise
    await _record_end(held, call_id, name, ended)
    return Answered(ended.status, ended.content, ended.stopped)


async def _run(call: Call, name: str, arguments: dict[str, Any]) -> _Ended:
    held, gate = call.held, call.gate or Gate(call.held)
    tool = TOOLS.get(name) if name in held.grants else await service_tool(held, name)
    if tool is None or (held.is_sub_run and name in TOOLS and not tool.given_to & SUB_RUNS):
        # On top of its grant: what is for no sub-run stays so, whatever it was granted (tech §1.4)
        return _stopped("refused", "not_granted", "This run has no such tool")
    try:
        given = tool.arguments.model_validate(arguments)
    except ValidationError as error:
        problems = [{"where": list(each["loc"]), "problem": each["msg"]} for each in error.errors()]
        return _stopped("failed", "invalid_arguments", "These arguments aren't valid", problems=problems)
    try:
        if RequestEffect.command in tool.commands:
            # What it does outside Jess never comes of a skill whose example wasn't checked
            await ready_for_effects(held)
        result = await tool.function(replace(call, commands=tool.commands), given)
    except CommandError as error:
        return await _refused(error, gate)
    except JessIsUpdatingError as error:
        return _stopped("refused", "updating", str(error))
    return await _done(tool, result, arguments, gate)


async def _done(tool: Tool, result: Result, arguments: dict[str, Any], gate: Gate) -> _Ended:
    loaded, declared = loaded_in(result.content), tool.answers is not None and isinstance(result.content, tool.answers)
    # What the model just wrote itself is no news to it
    own = {form for each in _texts(arguments) for form in (each, each.strip())}
    shown = await gate.answer(result.content, loaded.items, loaded.whole, declared=declared, own=own)
    loaded.untrusted |= shown.untrusted
    said = result.said[:_SAID_LENGTH]
    ends = {"output": result.output, "opens": result.opens, "stopped": result.stopped}
    return _Ended("done", said, shown.content, loaded, result.decision_id, **ends)


async def _refused(error: CommandError, gate: Gate) -> _Ended:
    """One that quotes items holds their words: marked, or held back, when those of any are someone else's."""
    refused = _stopped("refused", error.code, str(error), **error.details())
    if isinstance(error, AskedYouError):
        return replace(refused, decision_id=error.decision_id)
    if (loaded := loaded_in_refusal(error)) is None:
        return refused
    said = {name: each for name, each in refused.content.items() if name != "error"}
    async with gate.held.record.transaction() as session:
        outside = await outside_items(session, loaded.items, loaded.whole)
    quoted = Quoted(item_id=min(outside or loaded.items), said=said)
    shown = await gate.answer(quoted, loaded.items, loaded.whole)
    return replace(refused, content={"error": error.code, **shown.content["said"]}, loaded=loaded)


def _texts(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict | list):
        for each in value.values() if isinstance(value, dict) else value:
            yield from _texts(each)


def _stopped(status: Status, code: str, words: str, **details: Any) -> _Ended:  # noqa: ANN401 - as the API answers
    return _Ended(status, code, {"error": code, "detail": words, **details})


_NOT_DECLARED = _stopped("refused", "not_declared", "The script doesn't name this tool in its NEEDS")


async def _started(held: HeldRun, name: str, arguments: dict[str, Any]) -> UUID:
    call_id = uuid.uuid7()
    if name in TOOLS and TOOLS[name].unrecorded:
        arguments = {}
    async with held.record.transaction() as session:
        values = {"id": call_id, "user_id": await require_user(session), "run_id": held.id, "status": "running"}
        await session.execute(insert(ToolCall).values(**values, tool=name, arguments=arguments))
        await add_event(session, held.id, "tool_call", {"id": str(call_id), "tool": name, "status": "running"})
    return call_id


async def _record_end(held: HeldRun, call_id: UUID, name: str, ended: _Ended) -> None:
    """In a task of its own, so that a cancel of the run's job doesn't cut the record short."""
    await asyncio.shield(asyncio.create_task(_write_end(held, call_id, name, ended)))


async def _write_end(held: HeldRun, call_id: UUID, name: str, ended: _Ended) -> None:
    column = "result" if ended.status == "done" else "refusal"
    values = {"status": ended.status, column: ended.said, "decision_id": ended.decision_id}
    values["opens"] = ended.opens
    values["output"] = None if ended.output is None else plain(ended.output)
    async with held.record.transaction() as session:
        await session.execute(
            update(ToolCall).where(ToolCall.id == call_id).values(**values, finished_at=func.clock_timestamp())
        )
        if ended.loaded is not None:
            await record_sources(session, held.id, ended.loaded)
        said = {"id": str(call_id), "tool": name, "status": ended.status, "said": ended.said}
        await add_event(session, held.id, "tool_call", said)
