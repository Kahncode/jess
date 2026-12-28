"""
The database's last changes, saved among the local backups at once (tech §2.8, D186).

PostgreSQL saves a file of changes once it is closed: when it is full, or an hour or so after the last one
(`archive_timeout` in deploy/compose.yaml). Each copy to your bucket closes the one in use first, so it has every change.
"""

import asyncio

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

# Saving a file takes well under a second
SAVED_WITHIN_SECONDS = 20
_LOOK_SECONDS = 0.2


class ChangesNotSavedError(Exception):
    pass


async def save_changes(session: AsyncSession) -> str:
    """
    Close the file in use and wait until it is saved. Return its name: it and every one before are whole.

    ChangesNotSavedError: PostgreSQL refuses, or doesn't manage to save it. It goes on trying by itself.
    """
    try:
        async with session.begin_nested():
            # `- 1`: with nothing new since the last file, the position is the start of the next one, still in use
            closed = await session.execute(text("SELECT pg_walfile_name(pg_switch_wal() - 1)"))
            name: str = closed.scalar_one()
    except DBAPIError as error:
        msg = f"PostgreSQL refuses to close its file of changes: {error.orig}"
        raise ChangesNotSavedError(msg) from error
    clock = asyncio.get_running_loop()
    give_up_at = clock.time() + SAVED_WITHIN_SECONDS
    while not await _is_saved(session, name):
        if clock.time() >= give_up_at:
            msg = f"{name} isn't saved yet: see the log of the postgres container"
            raise ChangesNotSavedError(msg)
        await asyncio.sleep(_LOOK_SECONDS)
    return name


async def _is_saved(session: AsyncSession, name: str) -> bool:
    # A transaction keeps the statistics it read first
    await session.execute(text("SELECT pg_stat_clear_snapshot()"))
    last = (await session.execute(text("SELECT last_archived_wal FROM pg_stat_archiver"))).scalar_one()
    # Files are saved in the order of their names
    return last is not None and last >= name
