"""
User data: row-level security on every table with a `user_id`, and writes only through the command layer.

The fixture fills every such table through the code that writes it. A table added later without a row here fails the
first test, so it can't go untested.
"""

import asyncio
import uuid
from collections.abc import Iterator
from typing import LiteralString
from uuid import UUID

import psycopg
import pytest
from psycopg import sql
from psycopg.types.json import Jsonb
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import Actor, execute
from jess.commands.layer import OUTSIDE_THE_COMMAND_LAYER
from jess.commands.spaces import CreateSpace, list_spaces
from jess.db.database import Database
from jess.db.user import BOOKKEEPING_TABLES, UserAlreadyExistsError, create_user, current_user
from jess.jobs import defer, job
from jess.settings import JessSettings
from jess.worker.main import run_worker
from shared.core.event_loop import new_event_loop
from tests.databases import MigratedDatabases, ScratchDatabase
from tests.user_rows import fill

USER_TABLES: LiteralString = """
    SELECT table_name::text FROM information_schema.columns
    WHERE table_schema = 'public' AND column_name = 'user_id'
    UNION SELECT 'users'
"""
RECORDED_TABLES: LiteralString = """
    SELECT c.relname::text FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid WHERE t.tgname = 'record_change'
"""
KEYS: LiteralString = """
    SELECT a.attname::text FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
    WHERE i.indrelid = %s::regclass AND i.indisprimary
"""
# Those the database computes are written by nobody
GENERATED: LiteralString = "SELECT attname::text FROM pg_attribute WHERE attgenerated <> ''"


def _tables(connection: psycopg.Connection, query: LiteralString) -> set[str]:
    return {name for (name,) in connection.execute(query)}


@pytest.fixture(scope="module")
def filled(
    migrated_databases: MigratedDatabases, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[ScratchDatabase]:
    """
    A database of this file's own, filled once: that runs every command, and takes longer than all of the tests here.

    They only try what is refused, so none changes it for another.
    """

    async def fill_it(database: Database) -> None:
        async with database.transaction() as session:
            user = await create_user(session)
        async with database.transaction(user_id=user) as session:
            await fill(session)
        await database.close()

    with migrated_databases.given() as scratch:
        database = Database(scratch.settings().database, tmp_path_factory.mktemp("dätä of jess"))
        with asyncio.Runner(loop_factory=new_event_loop) as runner:
            runner.run(fill_it(database))
        yield scratch


@pytest.fixture
def app_connection(filled: ScratchDatabase) -> Iterator[psycopg.Connection]:
    with psycopg.connect(filled.app_url.render_as_string(hide_password=False)) as connection:
        yield connection


def _refused(connection: psycopg.Connection, statement: sql.Composed, params: tuple = ()) -> bool:
    """Whether the statement is refused, or changes no row."""
    try:
        with connection.transaction():
            return connection.execute(statement, params).rowcount == 0
    except psycopg.errors.InsufficientPrivilege:
        return True


def test_the_app_account_reads_and_writes_no_row_of_another_user(
    filled: ScratchDatabase, app_connection: psycopg.Connection
) -> None:
    with filled.owner_connection() as owner:
        tables = _tables(owner, USER_TABLES)
        rows = {
            t: owner.execute(sql.SQL("SELECT to_jsonb(t) FROM {} t LIMIT 1").format(sql.Identifier(t))).fetchone()
            for t in tables
        }
        keys = {t: owner.execute(KEYS, (t,)).fetchone() for t in tables}
        computed = _tables(owner, GENERATED)
    assert [t for t, row in rows.items() if row is None] == [], "fill() must write a row in every table of user data"
    # With no user, then as another one, on the same rows: filling every table is slow
    for user in (None, uuid.uuid4()):
        if user:
            app_connection.execute("SELECT set_config('jess.user_id', %s, false)", (str(user),))
        seen, written = {}, {}
        for table in sorted(tables):
            name, (key,) = sql.Identifier(table), (sql.Identifier(keys[table][0]),)  # pyright: ignore[reportOptionalSubscript]
            seen[table] = app_connection.execute(sql.SQL("SELECT count(*) FROM {}").format(name)).fetchone()
            row = rows[table][0]  # pyright: ignore[reportOptionalSubscript]
            columns = sql.SQL(", ").join(sql.Identifier(each) for each in row if each not in computed)
            added = sql.SQL("INSERT INTO {0} ({1}) SELECT {1} FROM jsonb_populate_record(NULL::{0}, %s::jsonb)")
            written[table] = [
                _refused(app_connection, sql.SQL("UPDATE {} SET {} = {}").format(name, key, key)),
                _refused(app_connection, sql.SQL("DELETE FROM {}").format(name)),
                _refused(app_connection, added.format(name, columns), (Jsonb(row),)),
            ]
        assert seen == dict.fromkeys(tables, (0,)), f"for {user}"
        assert written == {table: [True, True, True] for table in tables}, f"for {user}"


def test_every_table_with_a_user_id_is_recorded_by_the_command_layer_or_bookkeeping(
    migrated_database: ScratchDatabase,
) -> None:
    with migrated_database.owner_connection() as owner:
        user_tables, recorded = _tables(owner, USER_TABLES), _tables(owner, RECORDED_TABLES)
    assert recorded == user_tables - BOOKKEEPING_TABLES


def test_a_write_outside_the_command_layer_is_refused(
    filled: ScratchDatabase, app_connection: psycopg.Connection
) -> None:
    with filled.owner_connection() as owner:
        (user_id,) = owner.execute("SELECT id FROM users").fetchone()  # pyright: ignore[reportGeneralTypeIssues]
        recorded = _tables(owner, RECORDED_TABLES)
        keys = {t: owner.execute(KEYS, (t,)).fetchone()[0] for t in recorded}  # pyright: ignore[reportOptionalSubscript]
    app_connection.execute("SELECT set_config('jess.user_id', %s, false)", (str(user_id),))
    refused = []
    for table in sorted(recorded):
        key = sql.Identifier(keys[table])
        try:
            with app_connection.transaction():
                app_connection.execute(sql.SQL("UPDATE {} SET {} = {}").format(sql.Identifier(table), key, key))
        except psycopg.DatabaseError as error:
            if error.sqlstate == OUTSIDE_THE_COMMAND_LAYER:
                refused.append(table)
    assert refused == sorted(recorded)


async def test_one_instance_has_one_user(database: Database, user_id: UUID) -> None:  # noqa: ARG001
    with pytest.raises(UserAlreadyExistsError):
        async with database.transaction() as session:
            await create_user(session)


@job(name="tests.create_space")
async def create_space_in_a_job(session: AsyncSession, name: str) -> None:
    await execute(session, CreateSpace(name=name), actor=Actor.JESS)


async def test_a_job_acts_for_the_user_who_queued_it(database: Database, settings: JessSettings, user_id: UUID) -> None:
    async with database.transaction(user_id=user_id) as session:
        await defer(session, create_space_in_a_job, name="From a job")

    await run_worker(settings, wait=False, install_signal_handlers=False)

    async with database.transaction(user_id=user_id) as session:
        assert [space.name for space in await list_spaces(session)] == ["From a job"]
    async with database.transaction() as session:
        assert await current_user(session) is None
