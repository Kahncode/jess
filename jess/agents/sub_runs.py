"""
A run that starts another and waits for its typed result (tech §1.4, §1.8).

    report = await in_sub_run(held, SubTask(Role.RESEARCH, stable, text, Findings, grants, to_report))

It works in the process of the run that waits, under a lease of its own, and Stop ends both. Its model gets what the
task says and nothing else: not how to work with you, nor the core facts. Whatever its grants, it starts no other, asks
you nothing and causes no effect (`jess.tools.executor`, `NEVER_IN_A_SUB_RUN`).
"""

import asyncio
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from pydantic import BaseModel
from sqlalchemy import select

from jess.agents.loop import AgentLoop, Waiting
from jess.ai.client import ModelCalls
from jess.ai.failures import ModelCallError
from jess.commands.costs.ledger import Purpose
from jess.commands.layer import CommandError
from jess.commands.models.roles import Role
from jess.commands.runs.leases import HeldRun, NewRun, RunKind, finish, hold, open_run
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.fencing import RunStoppedError, check_fence
from jess.db.time_models import Run
from jess.outside.gate import Gate


class SubRunRefusedError(CommandError):
    code = "sub_run"

    def __init__(self) -> None:
        super().__init__("A run that another started can't start one")


class SubRunFailedError(CommandError):
    """It gave no result: why, as the run that asked tells you."""

    code = "stopped"

    def __init__(self, why: str = "It was stopped before it had an answer", code: str = "stopped") -> None:
        super().__init__(why)
        self.code = code  # pyright: ignore[reportAttributeAccessIssue] - this one's, not its class's


@dataclass(frozen=True)
class SubTask[T: BaseModel, R: BaseModel]:
    role: Role
    # The whole of its instructions, and what it is asked
    stable: str
    text: str
    output: type[T]
    grants: Iterable[str]
    # Its result, from what the model answered: kept with the run, for Show work
    result: Callable[[HeldRun, T], R]
    # What code puts in the run before it begins
    prepare: Callable[[HeldRun], None] = lambda _: None
    most_requests: int = 25
    most_seconds: float = 600
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))


async def in_sub_run[T: BaseModel, R: BaseModel](held: HeldRun, task: SubTask[T, R]) -> R:
    """Raises `SubRunFailedError` when it gave none, and `RunStoppedError` once the run that waits was stopped."""
    if held.is_sub_run:
        raise SubRunRefusedError
    async with held.work().transaction() as session:
        await check_fence(session)
        tainted = (await session.execute(select(Run.tainted).where(Run.id == held.id))).scalar_one()
        new = NewRun(RunKind.AGENT, "run", task.grants, parent_run_id=held.id, item_id=held.item_id, tainted=tainted)
        run_id = await open_run(session, new)
    try:
        async with hold(held.record, held.client, run_id) as sub_run:
            sub_run.for_chat = held.for_chat
            task.prepare(sub_run)
            return await _to_its_end(held, sub_run, task)
    except RunStoppedError:
        async with held.work().transaction() as session:
            # Both, unless it was this one alone
            await check_fence(session)
        raise SubRunFailedError from None


async def _to_its_end[T: BaseModel, R: BaseModel](held: HeldRun, sub_run: HeldRun, task: SubTask[T, R]) -> R:
    try:
        async with asyncio.timeout(task.most_seconds):
            result = task.result(sub_run, await _run(held, sub_run, task))
    except (ModelCallError, TimeoutError) as error:
        failed = _failure(error)
        await finish(sub_run, Outcome(result=RunResult.FAILED, output=f"Stopped: {failed}"))
        raise failed from error
    except RunStoppedError:
        raise
    except Exception as error:
        await finish(sub_run, Outcome(result=RunResult.FAILED, output=type(error).__name__))
        raise
    finally:
        held.unchecked |= sub_run.unchecked
    await finish(
        sub_run,
        Outcome(result=RunResult.DELIVER, output="Answered the run that asked"),
        {"result": result.model_dump(mode="json")},
    )
    return result


async def _run[T: BaseModel, R: BaseModel](held: HeldRun, sub_run: HeldRun, task: SubTask[T, R]) -> T:
    user_id = sub_run.record.user_id
    assert user_id is not None  # noqa: S101 - a run is someone's
    purpose = Purpose(task.role, item_id=held.item_id, routine=held.routine, run_id=sub_run.id)
    model = await ModelCalls(sub_run.record.database, sub_run.client).model(user_id, purpose)
    loop = AgentLoop(
        sub_run,
        model,
        task.stable,
        task.output,
        clock=task.clock,
        gate=Gate(sub_run),
        most_requests=task.most_requests,
    )
    ended = await loop.run(task.text)
    assert not isinstance(ended, Waiting)  # noqa: S101 - it has no tool that waits
    return ended


def _failure(error: Exception) -> SubRunFailedError:
    if isinstance(error, ModelCallError):
        return SubRunFailedError(str(error), error.code)
    return SubRunFailedError("It took too long, so there is no answer", "took_too_long")
