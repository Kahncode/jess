"""
The database of a process: one engine, and one transaction per unit of work (a request or a job).

`transaction()` commits when the block ends and rolls back when it raises, so a unit of work leaves either all of its
writes, and the jobs it queued, or none of them. It is also where the update pause applies (`jess.db.pause`): while Jess
is read-only, every transaction is, and a write raises `JessIsUpdatingError`.
"""

import asyncio
import contextvars
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import SecretStr
from sqlalchemy import URL, make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from jess.db.fencing import Fence, check_before_commit, fenced
from jess.db.pause import JessIsUpdatingError, apply_pause, refused_as_read_only
from jess.db.user import set_user
from shared.core.config import DatabaseSettings
from shared.core.logging import get_logger

# Connections are checked before use and replaced every 15 minutes, so a restarted PostgreSQL is reconnected to
_POOL_RECYCLE_SECONDS = 900


def sqlalchemy_url(url: SecretStr) -> URL:
    """The URL with psycopg as the driver, whichever driver it names."""
    return make_url(url.get_secret_value()).set(drivername="postgresql+psycopg")


def libpq_url(url: SecretStr) -> str:
    """The URL as psycopg and libpq take it, password included: never log it."""
    return make_url(url.get_secret_value()).set(drivername="postgresql").render_as_string(hide_password=False)


_AFTER_COMMIT = "jess.after_commit"
_ON_FAILURE = "jess.on_failure"
_DATA_ROOT = "jess.data_root"
_THROUGH = "jess.through"


def after_commit(session: AsyncSession, callback: Callable[[], None]) -> None:
    """Call it once the session's transaction is committed, and never if it isn't: for what this process then starts."""
    session.info.setdefault(_AFTER_COMMIT, []).append(callback)


def on_failure(session: AsyncSession, take_back: Callable[[], Awaitable[None] | None]) -> None:
    """
    Call it, in a thread, should the session's transaction fail before its commit: takes back what it did in files.

    One that gives a coroutine, for what it did at a provider, has it awaited. It may not use the session any more.
    The last given is called first, while the transaction still holds its locks. Not for a commit that itself fails:
    whether the database kept it isn't known then.
    """
    session.info.setdefault(_ON_FAILURE, []).append(take_back)


async def _to_its_end[T](doing: asyncio.Future[T]) -> T:
    cancelled: asyncio.CancelledError | None = None
    while not doing.done():
        try:
            await asyncio.wait([doing])
        except asyncio.CancelledError as error:
            cancelled = error
    if cancelled is not None:
        doing.exception()  # looked at, so asyncio doesn't report it as lost
        raise cancelled
    return doing.result()


async def in_thread_to_its_end[T](work: Callable[[], T]) -> T:
    """
    Do it in a thread, and wait for its end even when cancelled meanwhile: only then is the cancellation raised.

    For what changes files. `asyncio.to_thread` raises at once, while its thread goes on after the transaction ended.
    """
    # The thread's own future, not a task: nothing that cancels every task ends the wait before the thread
    return await _to_its_end(asyncio.get_running_loop().run_in_executor(None, contextvars.copy_context().run, work))


async def _take_back(session: AsyncSession) -> None:
    given: list[Callable[[], Awaitable[None] | None]] = session.info.pop(_ON_FAILURE, [])

    async def all_back() -> None:
        for take_back in reversed(given):
            try:
                if (left := await asyncio.to_thread(take_back)) is not None:
                    await left
            except Exception as error:  # noqa: BLE001 - what made the transaction fail is what is raised
                get_logger().error("What a failed transaction did in files could not be taken back", error=repr(error))

    if given:
        await _to_its_end(asyncio.ensure_future(all_back()))


def data_root(session: AsyncSession) -> Path | None:
    """The data folder (tech §1.13) of the process the session is of. None: it has none."""
    return session.info.get(_DATA_ROOT)


def through(session: AsyncSession) -> Any:  # noqa: ANN401 - this layer knows nothing of `secrets`
    """The client of `secrets` that the session's own work calls providers with: its run's, or the process's. None: none."""
    return session.info.get(_THROUGH)


class Database:
    # The process's client of `secrets`, given once it has one
    through: Any = None

    def __init__(self, settings: DatabaseSettings, data_root: Path | None = None) -> None:
        # Creating the engine opens no connection: the first transaction does
        self.engine = create_async_engine(
            sqlalchemy_url(settings.app_url()),
            pool_size=settings.pool_size,
            max_overflow=0,
            pool_pre_ping=True,
            pool_recycle=_POOL_RECYCLE_SECONDS,
        )
        self._sessions = async_sessionmaker(self.engine, expire_on_commit=False, info={_DATA_ROOT: data_root})

    @asynccontextmanager
    async def transaction(
        self,
        *,
        user_id: UUID | None = None,
        ignore_pause: bool = False,
        fence: Fence | None = None,
        through: Any = None,  # noqa: ANN401 - as below
    ) -> AsyncIterator[AsyncSession]:
        """
        A session in a transaction, committed at the end of the block and rolled back if it raises.

        `user_id` is the user it acts for (`jess.db.user`): without one, it sees and writes no user's rows.

        `fence`: the run it is for (`jess.db.fencing`): nothing of it is committed once the run's token isn't current.

        `through`: the run's own client of `secrets`, in the place of the process's (`through`).

        `ignore_pause` is for the worker's tick and the admin API's own state only: every other transaction, each
        request's and each job's, is read-only during an update.
        """
        try:
            async with self._sessions() as session, session.begin():
                session.info[_THROUGH] = through or self.through
                try:
                    if not ignore_pause:
                        await apply_pause(session)
                    if user_id is not None:
                        await set_user(session, user_id)
                    with fenced(session, fence):
                        yield session
                        await check_before_commit(session)
                except BaseException:
                    await _take_back(session)
                    raise
            for callback in session.info.pop(_AFTER_COMMIT, ()):
                callback()
        except Exception as error:
            if refused_as_read_only(error):
                raise JessIsUpdatingError from error
            raise

    async def close(self) -> None:
        await self.engine.dispose()
