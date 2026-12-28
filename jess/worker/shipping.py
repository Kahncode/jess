"""The worker's start: what this release ships is added to an instance set up before it, off until you turn it on."""

import asyncio

from jess.commands.rituals.shipping import ship
from jess.db.database import Database
from jess.db.pause import is_read_only
from jess.db.user import act_for_instance_user
from shared.core.logging import get_logger

RETRY_SECONDS = 60.0


async def ship_pass(database: Database) -> bool:
    """Whether it is done: not during an update. Before the user exists, setting Jess up adds them."""
    async with database.transaction() as session:
        if await is_read_only(session):
            return False
        if await act_for_instance_user(session) is not None:
            await ship(session)
    return True


async def ship_new(database: Database) -> None:
    """Once, tried again while it fails."""
    while True:
        try:
            if await ship_pass(database):
                return
        except Exception as error:  # noqa: BLE001 - an outage must not stop the worker
            get_logger().warning("What this release ships could not be added", error=repr(error))
        await asyncio.sleep(RETRY_SECONDS)
