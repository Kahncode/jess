"""The worker's loop that turns the nightly backups on: a routine goes on once it worked, and nobody has to ask for it."""

import asyncio
from datetime import UTC, datetime

from jess.commands.backups.nightly import try_first_backup
from jess.db.database import Database
from jess.db.pause import is_read_only
from jess.db.user import act_for_instance_user
from shared.core.logging import get_logger

INTERVAL_SECONDS = 60.0


async def first_backup_pass(database: Database, now: datetime) -> bool:
    """Try it if it never worked: not during an update, or before the user exists. Return whether it worked."""
    async with database.transaction() as session:
        if await is_read_only(session) or await act_for_instance_user(session) is None:
            return False
        return await try_first_backup(session, now)


async def turn_on_backups(database: Database) -> None:
    """Try until one worked, or until cancelled. A failed try shows in Automations."""
    while True:
        try:
            if await first_backup_pass(database, datetime.now(UTC)):
                return
        except Exception as error:  # noqa: BLE001 - an outage must not stop the worker
            get_logger().warning("The worker could not start the nightly backups", error=repr(error))
        await asyncio.sleep(INTERVAL_SECONDS)
