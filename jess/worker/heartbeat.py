"""
The worker's loop behind "I am running" (tech §1.15): the ping that, once it stops, makes an outside service alert you.

It goes out only when everything answers: the worker ticks, PostgreSQL says so, and `secrets`, which sends it, has its
vault open. A failed check sends nothing, and the silence is the alert. It goes on during an update.
"""

import asyncio

from jess.commands.secrets.client import SecretNotFoundError, SecretsClient
from jess.db.database import Database
from jess.db.user import act_for_instance_user
from jess.worker.tick import seconds_since_last_tick
from shared.core.logging import get_logger

INTERVAL_SECONDS = 300.0
# After a sign that wasn't sent: soon enough that a restart isn't taken for an outage
RETRY_SECONDS = 60.0
# A database that hangs fails the check
CHECK_SECONDS = 10.0


class WorkerStaleError(Exception):
    """The worker recorded no tick lately: its loops may be stuck."""


async def heartbeat_pass(database: Database, client: SecretsClient, stale_after_seconds: float) -> None:
    """Check, then have `secrets` ping. Raise when a check fails: nothing went out. No heartbeat set up: nothing to do."""
    async with asyncio.timeout(CHECK_SECONDS), database.transaction(ignore_pause=True) as session:
        elapsed = await seconds_since_last_tick(session)
        user_id = await act_for_instance_user(session)
    if elapsed is None or elapsed > stale_after_seconds:
        raise WorkerStaleError
    if user_id is None:
        return
    try:
        await client.say_alive(user_id)
    except SecretNotFoundError:
        return


async def keep_heartbeat(database: Database, client: SecretsClient, stale_after_seconds: float) -> None:
    """Ping every five minutes, until cancelled. An outage is logged once."""
    sent = True
    while True:
        try:
            await heartbeat_pass(database, client, stale_after_seconds)
            sent = True
        except Exception as error:  # noqa: BLE001 - an outage must not stop the worker
            if sent:
                get_logger().warning("The heartbeat was not sent", error=type(error).__name__)
            sent = False
        await asyncio.sleep(INTERVAL_SECONDS if sent else RETRY_SECONDS)
