"""The worker's loop that turns the nightly scripts on: a routine goes on once it worked, and nobody has to ask for it."""

import asyncio
from datetime import UTC, datetime

from jess.commands.backups import nightly, off_site
from jess.commands.backups.first import try_first
from jess.commands.workspaces import tidying
from jess.db.database import Database
from jess.db.pause import is_read_only
from jess.db.user import act_for_instance_user
from jess.settings import get_settings
from shared.core.logging import get_logger

INTERVAL_SECONDS = 60.0


async def first_backup_pass(database: Database, now: datetime) -> bool:
    """
    Try each that never worked: not during an update, or before the user exists. Return whether all did.

    The copy to the bucket is tried once there is one, which may be long after.
    """
    async with database.transaction() as session:
        if await is_read_only(session) or await act_for_instance_user(session) is None:
            return False
        worked = await try_first(session, nightly.ROUTINE, now)
        if get_settings().workspaces.root is not None:
            worked = await try_first(session, tidying.ROUTINE, now) and worked
        return await off_site.BUCKET.present(session) and await try_first(session, off_site.ROUTINE, now) and worked


async def turn_on_backups(database: Database) -> None:
    """Try until all worked, or until cancelled. A failed try shows in Automations."""
    while True:
        try:
            if await first_backup_pass(database, datetime.now(UTC)):
                return
        except Exception as error:  # noqa: BLE001 - an outage must not stop the worker
            get_logger().warning("The worker could not start the backups", error=repr(error))
        await asyncio.sleep(INTERVAL_SECONDS)
