"""Catching up after a sign-in (tech §5.1) while the worker reads the same account."""

from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from jess.commands.accounts.catching_up import catch_up
from jess.commands.calendars.syncing import sync_accounts
from jess.db.database import Database
from jess.settings import JessSettings
from tests.calendar_copy import NOW
from tests.calendar_desk import Desk, calendar_desk


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Desk]:
    async with calendar_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def test_catching_up_waits_for_the_sync_under_way_and_never_blocks_it(desk: Desk) -> None:
    jess, account = desk.copy.jess, desk.copy.account
    await desk.set_up()
    await desk.copy.sync()
    jess.google.end_sign_in("1001")
    await desk.copy.sync(NOW + timedelta(minutes=2))
    assert await jess.sign_in(str(account), "1001") == {"reconnected": str(account)}

    async def catching_up() -> None:
        async with desk.copy.database.transaction(user_id=desk.copy.user) as session:
            await session.execute(text("SET LOCAL lock_timeout = '10ms'"))
            await catch_up(session, jess.secrets, account, NOW + timedelta(minutes=4))

    async with desk.copy.database.transaction(user_id=desk.copy.user) as syncing:
        # A sync under way: it holds the account's syncs, and the account's row that it wrote
        assert await sync_accounts(syncing, jess.secrets, [account], NOW + timedelta(minutes=4)) == []
        with pytest.raises(OperationalError) as waited:
            await catching_up()
        assert isinstance(waited.value.orig, psycopg.errors.LockNotAvailable)
        # It waited for the syncs, not for the row: writing the row first would block a sync that hasn't written it yet
        assert "pg_advisory_xact_lock" in (waited.value.statement or "")

    done = await jess.catch_up(str(account))
    assert (done["problem"], done["jess_calendar"]["state"]) == (None, "ready")
