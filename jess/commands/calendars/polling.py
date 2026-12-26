"""
Polling (tech §2.3): each account is synced every minute or two, in a job of its own.

A job per account, so one that fails or hangs never holds the others. The worker's loop (`jess.worker.calendars`)
queues those that are due; a failure makes the account's next read wait longer (`syncing`).
"""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.syncing import INTERVAL, sync_accounts, try_lock
from jess.commands.connections.reading import save_reading
from jess.commands.secrets.client import SecretsClient
from jess.db.connection_models import Connection, ConnectionRead
from jess.jobs import defer, job
from jess.jobs.repeated import forget_ended, queued_values
from jess.settings import get_settings

_JOB = "calendars.sync"


@job(name=_JOB)
async def sync_calendars(session: AsyncSession, connection_id: str) -> None:
    client = SecretsClient(get_settings().secrets)
    try:
        await poll_account(session, client, UUID(connection_id), datetime.now(UTC))
    finally:
        await client.close()


async def poll_account(session: AsyncSession, client: SecretsClient, connection_id: UUID, now: datetime) -> None:
    """Sync the account, unless it was removed meanwhile. While its lock is held, it stays due: that may be a write."""
    if (await session.execute(select(Connection.id).where(Connection.id == connection_id))).first() is None:
        return
    if not await try_lock(session, connection_id):
        await session.execute(
            update(ConnectionRead).where(ConnectionRead.connection_id == connection_id).values(next_read_at=now)
        )
        return
    await sync_accounts(session, client, [connection_id], now)
    from jess.commands.planning.arriving import queue_after_sync  # noqa: PLC0415 - it uses the syncs

    await queue_after_sync(session, now)


async def queue_due(session: AsyncSession, now: datetime) -> list[UUID]:
    """Queue a job for each account that is due, unless its last one still waits. The accounts."""
    await forget_ended(session, _JOB)
    queued = await queued_values(session, _JOB, "connection_id")
    query = (
        select(Connection.id)
        .outerjoin(ConnectionRead, ConnectionRead.connection_id == Connection.id)
        .where(Connection.account_id.is_not(None))
        .where(or_(ConnectionRead.next_read_at.is_(None), ConnectionRead.next_read_at <= now))
        .order_by(Connection.id)
    )
    due = [each for each in (await session.execute(query)).scalars() if str(each) not in queued]
    for connection_id in due:
        # The job says when the next one is; this is for one that is cut short
        await save_reading(session, connection_id, {"next_read_at": now + INTERVAL})
        await defer(session, sync_calendars, connection_id=str(connection_id))
    return due
