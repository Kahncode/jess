"""Catching up after a sign-in (tech §5.1) while the worker reads the same account."""

import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.syncing import sync_accounts, wait_for_syncs
from jess.db.database import Database
from jess.settings import JessSettings
from tests.calendar_copy import NOW
from tests.calendar_desk import Desk, calendar_desk

_WAITING = text(
    "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted"
    " AND database = (SELECT oid FROM pg_database WHERE datname = current_database())"
)


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Desk]:
    async with calendar_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def _until_one_waits(session: AsyncSession) -> None:
    async with asyncio.timeout(10):
        while not (await session.execute(_WAITING)).scalar_one():  # noqa: ASYNC110 - only PostgreSQL knows
            await asyncio.sleep(0.02)


async def test_catching_up_waits_for_the_sync_under_way_and_never_blocks_it(desk: Desk) -> None:
    jess, account = desk.copy.jess, desk.copy.account
    await desk.set_up()
    await desk.copy.sync()
    jess.google.end_sign_in("1001")
    await desk.copy.sync(NOW + timedelta(minutes=2))
    assert await jess.sign_in(str(account), "1001") == {"reconnected": str(account)}

    async with desk.copy.database.transaction(user_id=desk.copy.user) as session:
        await wait_for_syncs(session, [account])
        catching_up = asyncio.create_task(jess.catch_up(str(account)))
        await _until_one_waits(session)
        # The sync writes the account's row now: nothing else holds it
        assert await sync_accounts(session, jess.secrets, [account], NOW + timedelta(minutes=4)) == []

    done = await catching_up
    assert (done["problem"], done["jess_calendar"]["state"]) == (None, "ready")
