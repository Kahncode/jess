"""
The worker's loop over the imports.

It has read those whose job was cut short, goes on with those that are gone through, and deletes the dumps that are due.
"""

import asyncio
from datetime import UTC, datetime

from jess.commands.importing.moving import look_after
from jess.commands.imports.deleting import delete_left_behind, queue_deleting
from jess.commands.imports.reading import queue_interrupted
from jess.db.database import Database
from jess.db.pause import is_read_only
from jess.db.user import act_for_instance_user
from shared.core.logging import get_logger

INTERVAL_SECONDS = 60.0


async def imports_pass(database: Database, now: datetime) -> None:
    """Nothing during an update, or before the user exists."""
    async with database.transaction() as session:
        if not await is_read_only(session) and await act_for_instance_user(session) is not None:
            await queue_interrupted(session)
            await look_after(session)
            await queue_deleting(session, now)
            await delete_left_behind(session)


async def watch_imports(database: Database) -> None:
    """Every minute, until cancelled. An outage is logged, and the next pass tries again."""
    while True:
        try:
            await imports_pass(database, datetime.now(UTC))
        except Exception as error:  # noqa: BLE001 - an outage must not stop the worker
            get_logger().warning("The worker could not look after the imports", error=type(error).__name__)
        await asyncio.sleep(INTERVAL_SECONDS)
