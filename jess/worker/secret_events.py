"""
The worker's loop over the vault: what happened there that no request recorded.

A secret's uses, and the recovery kit's version, which the host changes with a new master key: its card follows it.
"""

import asyncio

from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.recording import record_secret_events
from jess.commands.secrets.recovery_kit import follow_kit
from jess.db.database import Database
from jess.db.pause import is_read_only
from jess.db.user import act_for_instance_user
from shared.core.logging import get_logger

INTERVAL_SECONDS = 15.0


async def record_pass(database: Database, client: SecretsClient) -> None:
    """Record what waits in the vault: nothing during an update, or before the user exists."""
    async with database.transaction() as session:
        if not await is_read_only(session) and await act_for_instance_user(session) is not None:
            await record_secret_events(session, client)
            await follow_kit(session, await client.recovery_kit())


async def watch_secret_events(database: Database, client: SecretsClient) -> None:
    """Record every few seconds, until cancelled. An outage is logged once, and nothing is lost: the vault keeps it."""
    answering = True
    while True:
        try:
            await record_pass(database, client)
            answering = True
        except Exception as error:  # noqa: BLE001 - an outage must not stop the worker
            if answering:
                get_logger().warning("The worker could not read the vault's events", error=type(error).__name__)
            answering = False
        await asyncio.sleep(INTERVAL_SECONDS)
