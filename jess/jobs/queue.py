"""
The job queue: procrastinate, with its tables in Jess's database.

- `@job(name=...)` declares a job. It runs in its own transaction, given as its first argument: committed when the job
  returns, rolled back when it raises, so a failed job leaves no writes and no queued job behind.
- `await defer(session, task, **kwargs)` queues a job in the caller's transaction: it exists only once that transaction
  commits, so the job and the data it needs commit together, or not at all.
"""

from collections.abc import Awaitable, Callable
from typing import Any, Concatenate

import psycopg
from procrastinate import App, JobContext, PsycopgConnector
from procrastinate.tasks import Task
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.database import Database

# The worker gives each job the process's database through procrastinate's context, under this key
DATABASE_CONTEXT_KEY = "database"

# The worker runs it with a connector of its own (`jess.worker.main`). The API never opens it: it queues jobs on its
# sessions' connections
job_app = App(connector=PsycopgConnector(), import_paths=[])

type JobFunction[**P] = Callable[Concatenate[AsyncSession, P], Awaitable[None]]


def job[**P](*, name: str, queue: str = "default") -> Callable[[JobFunction[P]], Task[Any, Any, P]]:
    """Declare a job, which runs in its own transaction. `name` is what the queue stores: never rename it."""

    def register(function: JobFunction[P]) -> Task[Any, Any, P]:
        async def run(context: JobContext, *args: P.args, **kwargs: P.kwargs) -> None:
            database: Database = context.additional_context[DATABASE_CONTEXT_KEY]
            async with database.transaction() as session:
                await function(session, *args, **kwargs)

        run.__doc__ = function.__doc__
        return job_app.task(name=name, queue=queue, pass_context=True)(run)

    return register


async def defer[**P](session: AsyncSession, task: Task[Any, Any, P], *args: P.args, **kwargs: P.kwargs) -> int:
    """Queue a job in the session's transaction, and return its id. Arguments are keywords, stored as JSON."""
    connection = await session.connection()
    raw = await connection.get_raw_connection()
    driver_connection = raw.driver_connection
    if not isinstance(driver_connection, psycopg.AsyncConnection):
        msg = f"Jobs are queued on a psycopg connection, the session has {type(driver_connection).__name__}"
        raise TypeError(msg)
    return await task.configure(connection=driver_connection).defer_async(*args, **kwargs)
