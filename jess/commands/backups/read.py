"""When the last local backup was, and whether PostgreSQL still saves its changes (tech §2.8)."""

import asyncio
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from pydantic import AwareDatetime, BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.settings import BackupsSettings
from shared.backups import last_full_backup


class BackupsView(BaseModel):
    # The last change saved on this server: everything up to then can be brought back. None: nothing can yet
    on_server_at: AwareDatetime | None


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


async def read_backups(session: AsyncSession, settings: BackupsSettings) -> BackupsView:
    if settings.database is None:
        return BackupsView(on_server_at=None)
    found = await database_backups(session, settings.database)
    if found.full_at is None:
        return BackupsView(on_server_at=None)  # changes alone bring nothing back
    return BackupsView(on_server_at=max(found.full_at, found.changes_at or found.full_at))
