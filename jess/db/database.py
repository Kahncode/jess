"""
The database of a process: one engine, and one transaction per unit of work (a request or a job).

`transaction()` commits when the block ends and rolls back when it raises, so a unit of work leaves either all of its
writes, and the jobs it queued, or none of them.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from pydantic import SecretStr
from sqlalchemy import URL, make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from shared.core.config import DatabaseSettings

# Connections are checked before use and replaced every 15 minutes, so a restarted PostgreSQL is reconnected to
_POOL_RECYCLE_SECONDS = 900


def sqlalchemy_url(url: SecretStr) -> URL:
    """The URL with psycopg as the driver, whichever driver it names."""
    return make_url(url.get_secret_value()).set(drivername="postgresql+psycopg")


def libpq_url(url: SecretStr) -> str:
    """The URL as psycopg and libpq take it, password included: never log it."""
    return make_url(url.get_secret_value()).set(drivername="postgresql").render_as_string(hide_password=False)


class Database:
    def __init__(self, settings: DatabaseSettings) -> None:
        # Creating the engine opens no connection: the first transaction does
        self.engine = create_async_engine(
            sqlalchemy_url(settings.app_url()),
            pool_size=settings.pool_size,
            max_overflow=0,
            pool_pre_ping=True,
            pool_recycle=_POOL_RECYCLE_SECONDS,
        )
        self._sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AsyncSession]:
        """A session in a transaction, committed at the end of the block and rolled back if it raises."""
        async with self._sessions() as session, session.begin():
            yield session

    async def close(self) -> None:
        await self.engine.dispose()
