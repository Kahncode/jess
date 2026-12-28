"""A test's database holds nothing of the tests before it, though it may have been theirs."""

from typing import LiteralString

import psycopg
import pytest

from tests.databases import MigratedDatabases, ScratchDatabase, libpq

ADD_JOB: LiteralString = """
    INSERT INTO procrastinate_jobs (queue_name, task_name) VALUES ('queue', 'task') RETURNING id
"""


def _added_job(database: ScratchDatabase) -> tuple | None:
    """The id of a job added to it: 1, in a database no job was ever in."""
    with database.owner_connection() as owner:
        assert owner.execute("SELECT count(*) FROM procrastinate_events").fetchone() == (0,)
        return owner.execute(ADD_JOB).fetchone()


def test_a_database_given_again_has_no_row_and_cant_be_reached_by_the_test_before(
    migrated_databases: MigratedDatabases,
) -> None:
    with migrated_databases.given() as before:
        assert _added_job(before) == (1,)
        # Left connected, as a test may
        left = psycopg.connect(libpq(before.app_url), autocommit=True)

    with migrated_databases.given() as after:
        assert _added_job(after) == (1,)
        with pytest.raises(psycopg.OperationalError):
            left.execute("SELECT 1")
        with pytest.raises(psycopg.OperationalError):
            before.owner_connection()
    left.close()


@pytest.mark.parametrize(
    "change",
    [
        "ALTER TABLE spaces DISABLE TRIGGER ALL",
        "DROP TABLE worker_ticks",
        "GRANT TRUNCATE ON worker_ticks TO jess_app",
        "DELETE FROM update_pause",
        "DO $$ BEGIN EXECUTE format('REVOKE CONNECT ON DATABASE %I FROM jess_app', current_database()); END $$",
    ],
)
def test_a_database_changed_in_more_than_its_rows_is_not_given_again(
    migrated_databases: MigratedDatabases, change: LiteralString
) -> None:
    with migrated_databases.given() as changed, psycopg.connect(libpq(changed.admin_url), autocommit=True) as admin:
        oid = admin.execute("SELECT oid FROM pg_database WHERE datname = current_database()").fetchone()
        admin.execute(change)

    with migrated_databases.given() as after, after.owner_connection() as owner:
        assert owner.execute("SELECT count(*) FROM pg_database WHERE oid = %s", oid).fetchone() == (0,)
