"""
The folder a local server keeps from one run to the next: beside the workspaces, and no task's.

One process at a time has it, of the API and the worker alike: it starts from what the one before it kept, so neither
loses what the other wrote.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from sqlalchemy import text

from jess.commands.layer import CommandError
from jess.commands.workspaces.folder import Folder
from jess.db.database import Database

# More than one that isn't used takes to see that it is waited for, and to end (`kept`)
TURN_SECONDS = 90
_LOCK = text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))")
# A lock of one 64-bit key is shown as its two halves
_WAITED_FOR = text("""
    SELECT EXISTS (
        SELECT FROM pg_locks
        WHERE locktype = 'advisory' AND NOT granted AND objsubid = 1
            AND database = (SELECT oid FROM pg_database WHERE datname = current_database())
            AND (classid::bigint << 32) | objid::bigint = hashtextextended(:key, 0)
    )
""")


class ServerBusyError(CommandError):
    code = "server_busy"

    def __init__(self) -> None:
        super().__init__("Something else I do is using this service, and it can only be used by one at a time")


def folder_of(server_id: UUID) -> Folder:
    return Folder(server_id, within="server-folders")


@asynccontextmanager
async def turn_of(database: Database, server_id: UUID) -> AsyncIterator[None]:
    """
    Its folder is this block's alone. ServerBusyError: another kept it all this time.

    On a connection of its own, not in one of Jess's transactions: an update waits for the end of those.
    """
    async with database.engine.connect() as connection:
        try:
            async with asyncio.timeout(TURN_SECONDS):
                await connection.execute(_LOCK, {"key": _key(server_id)})
        except TimeoutError:
            raise ServerBusyError from None
        # Given up with the connection's transaction, however the block ends
        yield


async def is_waited_for(database: Database, server_id: UUID) -> bool:
    async with database.engine.connect() as connection:
        return bool((await connection.execute(_WAITED_FOR, {"key": _key(server_id)})).scalar_one())


def _key(server_id: UUID) -> str:
    return f"server-folder:{server_id}"
