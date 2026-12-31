"""
The jobs of agent runs (tech §1.8): each works in short transactions of its own, under the worker's cap on them.

`agent_job` declares one: its function gets the run, its lease held, and returns how it ended, or None once it wrote that
itself, with what else its end writes. `queue_run` records a run
and queues its job, before the jobs of less pressing runs: a chat's first, then a routine's, then the background's.
"""

import uuid
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from procrastinate.tasks import Task
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.runs.leases import HeldRun, NewRun, finish, hold, open_run
from jess.commands.runs.parking import Parked
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.secrets.client import SecretsClient
from jess.db.fencing import RunStoppedError
from jess.db.pause import JessIsUpdatingError
from jess.db.time_models import Run
from jess.jobs import AGENTS, Priority, Work, defer_run, long_job
from jess.settings import get_settings
from shared.core.logging import get_logger

type AgentFunction = Callable[[HeldRun], Awaitable[Outcome | Parked | None]]
_PRIORITIES = {
    "chat": Priority.CHAT,
    "wake": Priority.ROUTINE,
    "test_fire": Priority.ROUTINE,
    "routine_part": Priority.ROUTINE,
    # You wait for it
    "part_try": Priority.CHAT,
    "background": Priority.BACKGROUND,
}


def agent_job(*, name: str) -> Callable[[AgentFunction], Task[Any, Any, ...]]:
    """Declare an agent run's job. `name` is what the queue stores: never rename it."""

    def register(function: AgentFunction) -> Task[Any, Any, ...]:
        @long_job(name=name, queue=AGENTS)
        async def run(work: Work, run_id: str) -> None:
            client = SecretsClient(get_settings().secrets)
            try:
                async with hold(work, client, UUID(run_id)) as held:
                    ended = await _outcome(function, held)
                    if isinstance(ended, Parked):
                        # Ends here, so it holds no worker: your answer starts another from this state
                        await finish(held, ended.outcome, ended.stored(name))
                    elif ended is not None:
                        await finish(held, ended)
            finally:
                await client.close()

        return run

    return register


async def _outcome(function: AgentFunction, held: HeldRun) -> Outcome | Parked | None:
    try:
        return await function(held)
    except RunStoppedError, JessIsUpdatingError:
        raise
    except Exception as error:  # noqa: BLE001 - whatever stops it is how the run ended
        get_logger().exception("An agent run failed", run=str(held.id))
        return Outcome(result=RunResult.FAILED, output=type(error).__name__)


async def queue_run(session: AsyncSession, task: Task[Any, Any, ...], new: NewRun) -> UUID:
    """Record the run and queue its job, in the session's transaction. One started by another has its priority."""
    run_id = uuid.uuid7()
    job_id = await defer_run(session, task, await _priority(session, new), run_id=str(run_id))
    return await open_run(session, new, run_id=run_id, job_id=job_id)


async def _priority(session: AsyncSession, new: NewRun) -> Priority:
    trigger, parent = new.trigger, new.parent_run_id or new.resumes_run_id
    while trigger in {"run", "answer"}:
        query = select(Run.trigger, func.coalesce(Run.parent_run_id, Run.resumes_run_id)).where(Run.id == parent)
        trigger, parent = (await session.execute(query)).one()
    return _PRIORITIES[trigger]
