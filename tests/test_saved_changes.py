"""
The database's last changes, saved before each copy to the bucket (tech §2.8, D186).

On a PostgreSQL that saves its changes as the stack's does, and through the routine when they can't be saved.
"""

import os
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import psycopg
import pytest
from pytest_postgresql import factories
from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from jess.commands.backups import off_site as routine
from jess.commands.backups import saving
from jess.commands.runs.registry import RunResult
from jess.settings import BackupsSettings
from jess_backups.closing import let_jess_close
from tests.conftest import ROLES_SQL, ScratchDatabase
from tests.databases import create, libpq, scratch
from tests.test_off_site import USER, Jess, Server, jess, server  # noqa: F401 - two fixtures

# Saved nowhere, but counted as saved: `exit` is a command of every system's shell
_ARCHIVING = "-c jit=off -c synchronous_commit=off -c archive_mode=on -c archive_command='exit 0'"
archiving_proc = factories.postgresql_proc(port=None, postgres_options=_ARCHIVING)


@pytest.fixture
async def archiving(request: pytest.FixtureRequest) -> AsyncIterator[AsyncSession]:
    """A session of Jess's account on a server that saves its changes."""
    if os.environ.get("JESS_TEST_DATABASE_URL"):
        pytest.skip("It needs a server of its own")
    proc = request.getfixturevalue("archiving_proc")
    url = URL.create("postgresql", proc.user, proc.password or None, proc.host, proc.port, "postgres")
    with psycopg.connect(libpq(url), autocommit=True) as admin:
        admin.execute(ROLES_SQL.read_bytes())
    database = scratch(url, create(url))
    with database.owner_connection() as owner:
        owner.execute("CREATE TABLE notes (note text)")
        owner.execute("GRANT INSERT ON notes TO jess_app")
    assert let_jess_close(libpq(database.admin_url))
    engine = create_async_engine(database.app_url.set(drivername="postgresql+psycopg"))
    async with AsyncSession(engine) as session:
        yield session
    await engine.dispose()


async def test_a_change_just_made_is_in_the_files_saved(archiving: AsyncSession) -> None:
    await archiving.execute(text("INSERT INTO notes VALUES ('just now')"))
    await archiving.commit()
    holding = await archiving.scalar(text("SELECT pg_walfile_name(pg_current_wal_insert_lsn())"))

    saved_to = await saving.save_changes(archiving)

    assert saved_to >= holding
    # With nothing new, the file in use stays open: waiting for it would never end.
    # Later, not equal, if PostgreSQL wrote something of its own in between, as it does when idle
    assert await saving.save_changes(archiving) >= saved_to


async def test_the_changes_said_to_be_saved_go_with_the_copy_however_new(server: Server) -> None:  # noqa: F811
    first, last, later = (f"00000001000000000000000{number}" for number in (1, 2, 3))
    for name in (first, last, later):
        server.write(f"db/wal_005/{name}.zst", name, minutes_ago=0)
    server.write("data/data-2026-12-23.bundle", "half", minutes_ago=0)

    await server.off_site.copy(USER, last)

    new = [key for key in server.bucket.sent if "00000001" in key or "bundle" in key]
    assert new == [f"jess/db/wal_005/{name}.zst" for name in (first, last)]


@pytest.mark.parametrize("allowed", [True, False])
async def test_changes_that_can_t_be_saved_fail_the_run_and_the_rest_is_copied(
    jess: Jess,  # noqa: F811
    migrated_database: ScratchDatabase,
    user_id: UUID,
    monkeypatch: pytest.MonkeyPatch,
    *,
    allowed: bool,
) -> None:
    """The tests' server saves none; and Jess may not close the file until `backups` started."""
    backups = {"backups": BackupsSettings(database=Path("backups/db"))}
    settings = migrated_database.settings().model_copy(update=backups)
    monkeypatch.setattr(routine, "get_settings", lambda: settings)
    monkeypatch.setattr(saving, "SAVED_WITHIN_SECONDS", 0.1)
    if allowed:
        assert let_jess_close(libpq(migrated_database.admin_url))
    assert (await jess.set_up()).is_success

    async with jess.app.state.database.transaction(user_id=user_id) as session:
        done = await routine.copy_off_site(session, jess.app.state.secrets)

    assert done.result is RunResult.FAILED
    assert ("isn't saved yet" if allowed else "permission denied") in done.output
    assert any(key.endswith("_backup_stop_sentinel.json") for key in jess.server.bucket.objects)
