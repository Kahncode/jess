"""When the last backups were, here and in your bucket, the heartbeat's signs, how far back Jess can go, and whether PostgreSQL still saves its changes."""

import asyncio
from collections.abc import Awaitable, Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from pydantic import AwareDatetime, BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.backups.going_back import GoingBackView, read_going_back
from jess.commands.backups.restore_test import RestoreTestView, last_restore_test
from jess.commands.layer import CommandError
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import SecretNotFoundError
from jess.db.user import require_user
from jess.settings import BackupsSettings
from shared.backups import full_backups, last_full_backup
from shared.heartbeat_contract import HeartbeatView
from shared.secrets_contract import BucketView


class BackupsView(BaseModel):
    # The last change saved on this server: everything up to then can be brought back. None: nothing can yet
    on_server_at: AwareDatetime | None
    # Your bucket, never its key; None: none is set up, or `vault_answers` is false
    bucket: BucketView | None
    # The outside heartbeat's addresses and last signs (tech §1.15); None: none is set up, or `vault_answers` is false
    heartbeat: HeartbeatView | None
    vault_answers: bool
    off_site_every_minutes: int
    going_back: GoingBackView
    # The last time your bucket's backup was restored as a test; None: not yet
    last_test: RestoreTestView | None


@dataclass(frozen=True)
class DatabaseBackups:
    full_at: datetime | None
    # The last changes saved since; None just after PostgreSQL started again from a crash, which forgets it
    changes_at: datetime | None
    # The last try to save changes failed
    failing: bool


async def database_backups(session: AsyncSession, folder: Path) -> DatabaseBackups:
    query = text("""
        SELECT last_archived_time, coalesce(last_failed_time > coalesce(last_archived_time, '-infinity'), false)
        FROM pg_stat_archiver
    """)
    changes_at, failing = (await session.execute(query)).one()
    full_at = await asyncio.to_thread(last_full_backup, folder)
    return DatabaseBackups(full_at=full_at, changes_at=changes_at, failing=failing)


async def read_backups(session: AsyncSession, settings: BackupsSettings, secrets: SecretsClient) -> BackupsView:
    user, answers = await require_user(session), True
    try:
        bucket = await _if_set_up(secrets.bucket(user))
        heartbeat = await secrets.heartbeat()
    except CommandError:
        bucket, heartbeat, answers = None, None, False
    full = await asyncio.to_thread(full_backups, settings.database) if settings.database else {}
    return BackupsView(
        on_server_at=await _on_server_at(session, settings),
        bucket=bucket,
        heartbeat=heartbeat,
        vault_answers=answers,
        off_site_every_minutes=settings.off_site_every_minutes,
        going_back=await read_going_back(session, _earliest(full.values(), bucket)),
        last_test=await last_restore_test(session),
    )


async def earliest_moment(session: AsyncSession, settings: BackupsSettings, secrets: SecretsClient) -> datetime | None:
    """The oldest moment there is a backup of, on this server or in your bucket."""
    bucket = await _if_set_up(secrets.bucket(await require_user(session)))
    full = await asyncio.to_thread(full_backups, settings.database) if settings.database else {}
    return _earliest(full.values(), bucket)


def _earliest(full: Iterable[datetime], bucket: BucketView | None) -> datetime | None:
    return min([*full, *([bucket.since] if bucket and bucket.since else [])], default=None)


async def _if_set_up[T](asked: Awaitable[T]) -> T | None:
    try:
        return await asked
    except SecretNotFoundError:
        return None


async def _on_server_at(session: AsyncSession, settings: BackupsSettings) -> datetime | None:
    if settings.database is None:
        return None
    found = await database_backups(session, settings.database)
    if found.full_at is None:
        return None  # changes alone bring nothing back
    return max(found.full_at, found.changes_at or found.full_at)
