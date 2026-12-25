"""
The job queue: procrastinate, with its tables in Jess's database.

- `@job(name=...)` declares a job. It runs in its own transaction, given as its first argument: committed when the job
  returns, rolled back when it raises, so a failed job leaves no writes and no queued job behind.
- `await defer(session, task, **kwargs)` queues a job in the caller's transaction: it exists only once that transaction
  commits, so the job and the data it needs commit together, or not at all. The job's transaction acts for the user
  the caller's did (`jess.db.user`), or for none.

While the update pause is on (`jess.db.pause`), the worker starts no job: they stay queued until the updater lifts it.
"""

from collections.abc import Awaitable, Callable, Iterable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Concatenate
from uuid import UUID

import psycopg
from procrastinate import App, JobContext, PsycopgConnector
from procrastinate.jobs import Job
from procrastinate.manager import JobManager
from procrastinate.tasks import Task
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.database import Database
from jess.db.pause import jobs_may_start
from jess.db.user import current_user

# The worker gives each job the process's database through procrastinate's context, under this key
DATABASE_CONTEXT_KEY = "database"
# The user a job acts for, stored with its arguments by `defer`
USER_ARGUMENT = "jess_user_id"

# The worker runs it with a connector of its own (`jess.worker.main`). The API never opens it: it queues jobs on its
# sessions' connections
# The modules that declare jobs, imported by the worker
job_app = App(connector=PsycopgConnector(), import_paths=["jess.commands"])


class PausableJobManager(JobManager):
    """procrastinate's job manager, whose fetch finds no job while the update pause is on."""

    async def fetch_job(self, queues: Iterable[str] | None, worker_id: int) -> Job | None:
        connector = self.connector
        if not isinstance(connector, PsycopgConnector):
            msg = f"The worker runs on a PsycopgConnector, not {type(connector).__name__}"
            raise TypeError(msg)
        # The gate's transaction lasts until the job is marked as running: a pause committed after it waits for it
        async with connector.pool.connection() as gate, gate.transaction():
            if not await jobs_may_start(gate):
                return None
            return await super().fetch_job(queues, worker_id)


# Before any job is declared: tasks reach the manager through the app
job_app.job_manager = PausableJobManager(connector=job_app.connector)

type JobFunction[**P] = Callable[Concatenate[AsyncSession, P], Awaitable[None]]


def job[**P](*, name: str, queue: str = "default") -> Callable[[JobFunction[P]], Task[Any, Any, P]]:
    """Declare a job, which runs in its own transaction. `name` is what the queue stores: never rename it."""

    def register(function: JobFunction[P]) -> Task[Any, Any, P]:
        async def run(context: JobContext, *args: P.args, **kwargs: P.kwargs) -> None:
            database: Database = context.additional_context[DATABASE_CONTEXT_KEY]
            user_id = kwargs.pop(USER_ARGUMENT, None)
            async with database.transaction(user_id=UUID(str(user_id)) if user_id else None) as session:
                await function(session, *args, **kwargs)

        run.__doc__ = function.__doc__
        return job_app.task(name=name, queue=queue, pass_context=True)(run)

    return register


@dataclass(frozen=True)
class Work:
    """What a job without a transaction of its own works in: as many as it needs, each for the user who queued it."""

    database: Database
    user_id: UUID | None

    def transaction(self) -> AbstractAsyncContextManager[AsyncSession]:
        return self.database.transaction(user_id=self.user_id)


type LongJobFunction[**P] = Callable[Concatenate[Work, P], Awaitable[None]]


def long_job[**P](*, name: str, queue: str = "default") -> Callable[[LongJobFunction[P]], Task[Any, Any, P]]:
    """
    Declare a job that holds no transaction while it works, for one that computes or waits for seconds.

    It opens its own from its first argument, so one that fails keeps what it committed before: it records where it is.
    """

    def register(function: LongJobFunction[P]) -> Task[Any, Any, P]:
        async def run(context: JobContext, *args: P.args, **kwargs: P.kwargs) -> None:
            user_id = kwargs.pop(USER_ARGUMENT, None)
            database: Database = context.additional_context[DATABASE_CONTEXT_KEY]
            await function(Work(database, UUID(str(user_id)) if user_id else None), *args, **kwargs)

        run.__doc__ = function.__doc__
        return job_app.task(name=name, queue=queue, pass_context=True)(run)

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


async def _defer(
    session: AsyncSession, task: Task[Any, Any, ...], at: datetime | None, args: tuple[Any, ...], kwargs: dict[str, Any]
) -> int:
    user_id = await current_user(session)
    arguments: dict[str, Any] = kwargs | ({USER_ARGUMENT: str(user_id)} if user_id else {})
    connection = await session.connection()
    raw = await connection.get_raw_connection()
    driver_connection = raw.driver_connection
    if not isinstance(driver_connection, psycopg.AsyncConnection):
        msg = f"Jobs are queued on a psycopg connection, the session has {type(driver_connection).__name__}"
        raise TypeError(msg)
    return await task.configure(connection=driver_connection, schedule_at=at).defer_async(*args, **arguments)
