"""
What going back leaves as it is now (tech §2.8): the host tools' own SQL, on a real database with Jess's own rows.

The database of then differs in each of them: a passkey and a device removed since, others added since, another
secret inventory.
"""

import shutil
import subprocess
from pathlib import Path
from typing import LiteralString
from uuid import UUID

import psycopg
from jess_host.go_back import kept
from sqlalchemy.engine import URL

from jess.commands import Actor, execute
from jess.commands.secrets.recording import record_secret_events
from jess.commands.spaces import CreateSpace
from jess.db.database import Database
from jess.db.pause import PauseState, set_pause
from tests.conftest import ScratchDatabase, signed_in_token
from tests.push_desk import fill_push
from tests.secrets_service import FakeVault, added, used

ROWS: LiteralString = """
    SELECT 'passkey', id::text FROM passkeys UNION ALL SELECT 'session', passkey_id::text FROM sessions
    UNION ALL SELECT 'secret', id::text FROM secrets UNION ALL SELECT 'use', secret_id::text FROM secret_uses
    UNION ALL SELECT 'device', id::text FROM push_subscriptions
"""


def _run(url: URL, *argv: str, given: str = "") -> subprocess.CompletedProcess[str]:
    program = shutil.which(argv[0])
    assert program is not None
    address = url.set(drivername="postgresql").render_as_string(hide_password=False)
    return subprocess.run(  # noqa: S603 - the PostgreSQL tools, on a scratch database
        [program, *argv[1:], "--dbname", address], input=given, capture_output=True, text=True, timeout=30, check=False
    )


def _dump(database: ScratchDatabase) -> str:
    dumped = _run(database.admin_url, *kept.dump_arguments())
    assert dumped.returncode == 0, dumped.stderr
    return kept.BEFORE + dumped.stdout + kept.AFTER


def _rows(admin: psycopg.Connection) -> list[tuple[str, str]]:
    return sorted(admin.execute(ROWS).fetchall())


async def test_the_database_of_then_gets_the_passkeys_and_the_secrets_of_now(
    migrated_database: ScratchDatabase, database: Database, user_id: UUID, tmp_path: Path
) -> None:
    async with database.transaction(user_id=user_id) as session:
        await execute(session, CreateSpace(name="Made since"), actor=Actor.YOU)
        await signed_in_token(session)
        await fill_push(session)
        await record_secret_events(session, FakeVault([added(user_id), used(user_id)]))
    with psycopg.connect(
        migrated_database.admin_url.set(drivername="postgresql").render_as_string(hide_password=False), autocommit=True
    ) as admin:
        admin.execute("UPDATE secrets SET space_id = (SELECT id FROM spaces WHERE name = 'Made since')")
        now = _rows(admin)
        script = tmp_path / "kept é.sql"
        script.write_text(_dump(migrated_database), encoding="utf-8")
        # Then: no such space, no secret yet, and a passkey and a device you removed since, with a notification on its way
        admin.execute(
            "TRUNCATE app_notices, push_messages, push_subscriptions, sessions, passkeys, secret_uses, secrets"
        )
        admin.execute("SET session_replication_role = replica")
        admin.execute("DELETE FROM spaces WHERE name = 'Made since'")
        async with database.transaction(user_id=user_id) as session:
            await fill_push(session)
        assert _rows(admin) != now

        loaded = _run(
            migrated_database.admin_url, "psql", "--no-psqlrc", "--quiet", given=script.read_text(encoding="utf-8")
        )

        assert loaded.returncode == 0, loaded.stderr
        assert {kind for kind, _ in now} == {"passkey", "session", "device", "secret", "use"}
        assert _rows(admin) == now
        assert admin.execute("SELECT count(*) FROM secrets WHERE space_id IS NOT NULL").fetchone() == (0,)
        assert admin.execute("SELECT count(*) FROM push_messages").fetchone() == (0,)
        assert admin.execute("SELECT count(*) FROM app_notices").fetchone() == (0,)
        # Nothing runs on it before Jess is healthy
        assert admin.execute("SELECT state FROM update_pause").fetchone() == ("read_only",)


async def test_the_inventory_still_follows_a_vault_that_holds_events_recorded_before_going_back(
    migrated_database: ScratchDatabase, database: Database, user_id: UUID
) -> None:
    vault = FakeVault([added(user_id), used(user_id)])
    async with database.transaction(user_id=user_id) as session:
        await record_secret_events(session, vault)
    assert len(vault.waiting) == 2
    script = _dump(migrated_database)
    with psycopg.connect(
        migrated_database.admin_url.set(drivername="postgresql").render_as_string(hide_password=False), autocommit=True
    ) as admin:
        now = _rows(admin)
        # Then: neither the secret nor the Activity entries that say its events are recorded
        admin.execute("TRUNCATE secret_uses, secrets")
        admin.execute("TRUNCATE change_sets CASCADE")
        loaded = _run(migrated_database.admin_url, "psql", "--no-psqlrc", "--quiet", given=script)
        assert loaded.returncode == 0, loaded.stderr
        async with database.transaction(ignore_pause=True) as session:
            await set_pause(session, PauseState.NONE)

        # The second pass forgets what the first recorded
        for _ in range(2):
            async with database.transaction(user_id=user_id) as session:
                await record_secret_events(session, vault)

        assert vault.waiting == []
        assert _rows(admin) == now
        assert admin.execute("SELECT count(*) FROM change_sets").fetchone() == (2,)


async def test_a_moment_before_jess_had_a_user_is_refused(
    migrated_database: ScratchDatabase, database: Database, user_id: UUID
) -> None:
    async with database.transaction(user_id=user_id) as session:
        await signed_in_token(session)
    script = _dump(migrated_database)
    with psycopg.connect(
        migrated_database.admin_url.set(drivername="postgresql").render_as_string(hide_password=False), autocommit=True
    ) as admin:
        admin.execute("TRUNCATE users CASCADE")

    loaded = _run(migrated_database.admin_url, "psql", "--no-psqlrc", "--quiet", given=script)

    assert loaded.returncode != 0
    assert "no user yet" in loaded.stderr
