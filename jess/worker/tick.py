"""The worker's tick: proof, in the database, that the worker is alive. Readiness reads it (`jess.api.health`)."""

import asyncio
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.database import Database
from shared.core.logging import get_logger

# One worker per instance for now. Several would each tick under their own name
WORKER_NAME = "worker"


async def record_tick(database: Database, worker: str = WORKER_NAME) -> None:
    # The tick goes on during an update: the updater's health check reads it
    async with database.transaction(ignore_pause=True) as session:
        # M0's acceptance (#7), reverted right after: on a server with this marker table, the release is unhealthy
        if await session.scalar(text("SELECT to_regclass('public.acceptance_marker') IS NOT NULL")):
            return
        await session.execute(
            text(
                "INSERT INTO worker_ticks (worker, ticked_at) VALUES (:worker, now())"
                " ON CONFLICT (worker) DO UPDATE SET ticked_at = excluded.ticked_at"
            ),
            {"worker": worker},
        )


async def tick_once(database: Database, heartbeat_path: Path | None = None) -> None:
    """Record a tick, then touch the heartbeat file, which the container's health check reads."""
    await record_tick(database)
    if heartbeat_path is not None:
        await asyncio.to_thread(heartbeat_path.touch)


async def tick_forever(database: Database, interval_seconds: float, heartbeat_path: Path | None = None) -> None:
    """Tick at once, then every interval. A failed tick is logged and the next one tried: readiness shows the gap."""
    while True:
        try:
            await tick_once(database, heartbeat_path)
        except Exception as error:  # noqa: BLE001 - a database outage must not stop the worker
            get_logger().warning("The worker could not record its tick", error=repr(error))
        await asyncio.sleep(interval_seconds)


async def seconds_since_last_tick(session: AsyncSession) -> float | None:
    """Seconds since the most recent tick of any worker, by the database's clock; None if no worker ever ticked."""
    result = await session.execute(text("SELECT now() - max(ticked_at) FROM worker_ticks"))
    elapsed = result.scalar_one()
    return None if elapsed is None else elapsed.total_seconds()
