"""
The job queue: procrastinate, with its tables in Jess's database.

- `@job(name=...)` declares a job. It runs in its own transaction, given as its first argument: committed when the job
  returns, rolled back when it raises, so a failed job leaves no writes and no queued job behind.
- `await defer(session, task, **kwargs)` queues a job in the caller's transaction: it exists only once that transaction
  commits, so the job and the data it needs commit together, or not at all. The job's transaction acts for the user
  the caller's did (`jess.db.user`), or for none.

The highest priority starts first (`Priority`), then the oldest. Agent runs have a queue of their own (`AGENTS`), so that
the worker runs only so many at once while scripts and the solver go on (tech §1.8).

While the update pause is on (`jess.db.pause`), the worker starts no job: they stay queued until the updater lifts it.
"""

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from enum import IntEnum
from typing import Any, Concatenate, Self
from uuid import UUID

import psycopg
from procrastinate import App, JobContext, PsycopgConnector
from procrastinate.jobs import Job
from procrastinate.manager import JobManager
from procrastinate.tasks import Task
from psycopg import sql
from psycopg.rows import tuple_row
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.agent import OfAgent, limit_to_key
from jess.db.database import Database
from jess.db.fencing import Fence, RunStoppedError
from jess.db.pause import jobs_may_start
from jess.db.user import current_user
from shared.core.logging import get_logger

# The worker gives each job the process's database through procrastinate's context, under this key
DATABASE_CONTEXT_KEY = "database"
# The user a job acts for, stored with its arguments by `defer`
USER_ARGUMENT = "jess_user_id"

# The worker runs it with a connector of its own (`jess.worker.main`). The API never opens it: it queues jobs on its
# sessions' connections
# The modules that declare jobs, imported by the worker
job_app = App(connector=PsycopgConnector(), import_paths=["jess.commands"])


# The queue of the agent runs' jobs
AGENTS = "agents"
_DEFAULT = "default"
_AGENTS_RUNNING = sql.SQL(
    "SELECT count(*) FROM procrastinate_jobs WHERE queue_name = {} AND status = 'doing' AND worker_id IS NOT NULL"
).format(AGENTS)


class Priority(IntEnum):
    """Which queued job starts first (tech §1.8)."""

    # You asked, and wait for it
    CHAT = 20
    # The time engine's scripts, reminders and syncs
    ROUTINE = 10
    # Jess's own backlog, and slow burn
    BACKGROUND = 0


class PausableJobManager(JobManager):
    """
    procrastinate's job manager, whose fetch finds no job while the update pause is on.

    It leaves the agent runs in their queue while `agent_runs_at_once` of them run. The one worker fetches one job at a
    time, so two fetches never count the same.
    """

    agent_runs_at_once = 1

    async def fetch_job(self, queues: Iterable[str] | None, worker_id: int) -> Job | None:
        connector = self.connector
        if not isinstance(connector, PsycopgConnector):
            msg = f"The worker runs on a PsycopgConnector, not {type(connector).__name__}"
            raise TypeError(msg)
        # The gate's transaction lasts until the job is marked as running: a pause committed after it waits for it
        async with connector.pool.connection() as gate, gate.transaction():
            if not await jobs_may_start(gate):
                return None
            async with gate.cursor(row_factory=tuple_row) as cursor:
                await cursor.execute(_AGENTS_RUNNING)
                row = await cursor.fetchone()
            if row is not None and row[0] >= self.agent_runs_at_once:
                queues = [_DEFAULT]
            return await super().fetch_job(queues, worker_id)


# Before any job is declared: tasks reach the manager through the app
job_manager = PausableJobManager(connector=job_app.connector)
job_app.job_manager = job_manager

type JobFunction[**P] = Callable[Concatenate[AsyncSession, P], Awaitable[None]]


def job[**P](*, name: str, priority: Priority = Priority.ROUTINE) -> Callable[[JobFunction[P]], Task[Any, Any, P]]:
    """Declare a job, which runs in its own transaction. `name` is what the queue stores: never rename it."""

    def register(function: JobFunction[P]) -> Task[Any, Any, P]:
        async def run(context: JobContext, *args: P.args, **kwargs: P.kwargs) -> None:
            database: Database = context.additional_context[DATABASE_CONTEXT_KEY]
            user_id = kwargs.pop(USER_ARGUMENT, None)
            with _stopped_quietly(name):
                async with database.transaction(user_id=UUID(str(user_id)) if user_id else None) as session:
                    await function(session, *args, **kwargs)

        run.__doc__ = function.__doc__
        return job_app.task(name=name, queue=_DEFAULT, priority=priority, pass_context=True)(run)

    return register


@contextmanager
def _stopped_quietly(name: str) -> Iterator[None]:
    """A job whose run was stopped ends there, its transaction rolled back: that isn't a failure."""
    try:
        yield
    except RunStoppedError:
        get_logger().info("A job ended with its run, which was stopped", job=name)


@dataclass(frozen=True)
class Work:
    """What a job without a transaction of its own works in: as many as it needs, each for the user who queued it."""

    database: Database
    user_id: UUID | None
    # The run it is done for: each transaction is refused once its token isn't current
    fence: Fence | None = None
    # The run is of a chat of an agent of yours: each transaction shows what is in its key's spaces alone
    of_agent: OfAgent | None = None
    # The job itself, which Stop cancels for a run it opens (`jess.commands.runs.stopping`)
    job_id: int | None = None
    # The run's client of `secrets`, which carries its lease. None: the process's
    through: Any = None

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AsyncSession]:
        async with self.database.transaction(user_id=self.user_id, fence=self.fence, through=self.through) as session:
            if self.of_agent is not None:
                await limit_to_key(session, self.of_agent, at_work=self.fence is not None)
            yield session

    def outside_run(self) -> Self:
        """For what Jess keeps up to date itself, whoever asks: never part of the run's change set."""
        return replace(self, fence=None)


type LongJobFunction[**P] = Callable[Concatenate[Work, P], Awaitable[None]]


def long_job[**P](
    *, name: str, queue: str = _DEFAULT, priority: Priority = Priority.ROUTINE
) -> Callable[[LongJobFunction[P]], Task[Any, Any, P]]:
    """
    Declare a job that holds no transaction while it works, for one that computes or waits for seconds.

    It opens its own from its first argument, so one that fails keeps what it committed before: it records where it is.
    """

    def register(function: LongJobFunction[P]) -> Task[Any, Any, P]:
        async def run(context: JobContext, *args: P.args, **kwargs: P.kwargs) -> None:
            user_id = kwargs.pop(USER_ARGUMENT, None)
            database: Database = context.additional_context[DATABASE_CONTEXT_KEY]
            with _stopped_quietly(name):
                work = Work(database, UUID(str(user_id)) if user_id else None, job_id=context.job.id)
                await function(work, *args, **kwargs)

        run.__doc__ = function.__doc__
        return job_app.task(name=name, queue=queue, priority=priority, pass_context=True)(run)

    return register


async def defer[**P](session: AsyncSession, task: Task[Any, Any, P], *args: P.args, **kwargs: P.kwargs) -> int:
    """
    Queue a job in the session's transaction, and return its id. Arguments are keywords, stored as JSON.

    The job acts for the transaction's user, if it has one.
    """
    return await _defer(session, task, None, args, dict(kwargs))


async def defer_at[**P](
    session: AsyncSession, at: datetime, task: Task[Any, Any, P], *args: P.args, **kwargs: P.kwargs
) -> int:
    """Queue a job as `defer` does, to run once `at` has come."""
    return await _defer(session, task, at, args, dict(kwargs))


async def defer_run[**P](
    session: AsyncSession, task: Task[Any, Any, P], priority: Priority, *args: P.args, **kwargs: P.kwargs
) -> int:
    """
    Queue an agent run's job as `defer` does, with the priority of what it is for.

    Its lock is its own: procrastinate looks for the next job at once when one with a lock ends, and only every few
    seconds otherwise, so a run held back by the cap starts as soon as there is room.
    """
    return await _defer(session, task, None, args, dict(kwargs), priority=priority, lock=f"run:{uuid.uuid7()}")


async def _defer(
    session: AsyncSession,
    task: Task[Any, Any, ...],
    at: datetime | None,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    **options: Any,  # noqa: ANN401 - procrastinate's own
) -> int:
    user_id = await current_user(session)
    arguments: dict[str, Any] = kwargs | ({USER_ARGUMENT: str(user_id)} if user_id else {})
    connection = await session.connection()
    raw = await connection.get_raw_connection()
    driver_connection = raw.driver_connection
    if not isinstance(driver_connection, psycopg.AsyncConnection):
        msg = f"Jobs are queued on a psycopg connection, the session has {type(driver_connection).__name__}"
        raise TypeError(msg)
    return await task.configure(connection=driver_connection, schedule_at=at, **options).defer_async(*args, **arguments)
