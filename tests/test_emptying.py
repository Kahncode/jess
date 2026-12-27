"""A test's database is given to the next one only once nothing tells it from a new copy (`tests.emptying`)."""

import uuid
from typing import LiteralString

import psycopg
import pytest

from jess.commands import Actor, execute
from jess.commands.spaces import CreateSpace
from jess.db.database import Database
from tests.conftest import ScratchDatabase
from tests.emptying import Fresh, emptied, look

HELD: LiteralString = """
    SELECT relname::text FROM pg_class
    WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace AND (pg_relation_size(oid) > 0 OR reltuples <> -1)
"""
STARTED: LiteralString = "SELECT sequencename FROM pg_sequences WHERE last_value IS NOT NULL"


def admin_of(database: ScratchDatabase) -> psycopg.Connection:
    url = database.admin_url.set(drivername="postgresql").render_as_string(hide_password=False)
    return psycopg.connect(url, autocommit=True)


async def test_emptied_it_is_as_a_new_copy(
    migrated_database: ScratchDatabase, database: Database, user_id: uuid.UUID
) -> None:
    with admin_of(migrated_database) as admin:
        async with database.transaction(user_id=user_id) as session:
            await execute(session, CreateSpace(name="Left behind"), actor=Actor.YOU)
        assert admin.execute("SELECT count(*) FROM spaces").fetchone() == (1,)

        # `user_id` committed the user before: the rows of the migrations are those of the tables it isn't in
        fresh = Fresh(look(admin).schema, {"update_pause": look(admin).rows["update_pause"]})
        assert emptied(admin, fresh)

        assert admin.execute(HELD).fetchall() == [("update_pause",)]
        assert admin.execute(STARTED).fetchall() == []


@pytest.mark.parametrize(
    "change",
    [
        "ALTER TABLE spaces ADD COLUMN extra int",
        "ALTER TABLE spaces DISABLE ROW LEVEL SECURITY",
        "DROP TRIGGER record_change ON spaces",
        "GRANT DELETE ON update_pause TO PUBLIC",
        "UPDATE update_pause SET state = 'read_only'",
    ],
)
def test_changed_it_is_no_other_tests(migrated_database: ScratchDatabase, change: LiteralString) -> None:
    with admin_of(migrated_database) as admin:
        fresh = look(admin)
        assert emptied(admin, fresh)
        admin.execute(change)
        assert not emptied(admin, fresh)
