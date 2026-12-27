"""At the worker's start: the files that going back to a time, or a restore, left missing come back from their copies."""

import asyncio

from jess.commands.sources.keeping import bring_back_missing
from jess.db.database import Database
from jess.db.user import act_for_instance_user
from shared.core.logging import get_logger

RETRY_SECONDS = 60.0


async def bring_files_back(database: Database) -> None:
    """Once, whatever the pause: it writes files, never the database. Tried again while it fails."""
    while True:
        try:
            async with database.transaction() as session:
                if await act_for_instance_user(session) is not None:
                    await bring_back_missing(session)
        except Exception as error:  # noqa: BLE001 - an outage must not stop the worker
            get_logger().warning("The files of sources could not be checked", error=repr(error))
        else:
            return
        await asyncio.sleep(RETRY_SECONDS)
