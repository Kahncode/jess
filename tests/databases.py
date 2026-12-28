"""The databases the tests run on, on a real PostgreSQL: the fixtures of `tests/conftest.py` give them."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import LiteralString

import psycopg
from alembic import command
from psycopg import sql
from pydantic import SecretStr
from sqlalchemy import URL, create_engine, pool

from jess.db.database import sqlalchemy_url
from jess.migrate import migration_config
from jess.settings import JessSettings
from shared.core.config import DatabaseSettings

# The passwords of dev/postgres/10-roles.sql
OWNER = "jess_owner"
OWNER_PASSWORD = "jess_owner_dev"  # noqa: S105
APP = "jess_app"
APP_PASSWORD = "jess_app_dev"  # noqa: S105

# Deleted rows stay in the files, and slow the queries down: after this many tests, a new copy
_TESTS_PER_DATABASE = 20

# What a schema, its functions and its rights are written in: any change leaves a newer row, or one less
_CATALOGS = [
    "pg_attrdef",
    "pg_attribute",
    "pg_class",
    "pg_constraint",
    "pg_default_acl",
    "pg_description",
    "pg_enum",
    "pg_event_trigger",
    "pg_extension",
    "pg_index",
    "pg_inherits",
    "pg_largeobject_metadata",
    "pg_namespace",
    "pg_policy",
    "pg_proc",
    "pg_rewrite",
    "pg_sequence",
    "pg_statistic_ext",
    "pg_trigger",
    "pg_type",
]
_DATABASE: LiteralString = """
    SELECT datacl::text, (SELECT array_agg(s::text ORDER BY s::text) FROM pg_db_role_setting s WHERE setdatabase = d.oid)
    FROM pg_database d WHERE datname = current_database()
"""
_TABLES: LiteralString = """
    SELECT relname::text FROM pg_class
    WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace AND pg_relation_size(oid) > 0 ORDER BY 1
"""
_RESTART: LiteralString = """
    SELECT setval(format('%I.%I', schemaname, sequencename)::regclass, start_value, false)
    FROM pg_sequences WHERE last_value IS NOT NULL
"""


@dataclass(frozen=True)
class ScratchDatabase:
    admin_url: URL  # superuser
    owner_url: URL
    app_url: URL

    def settings(self) -> JessSettings:
        """The test config, on this database."""
        database = DatabaseSettings(
            url=SecretStr(self.app_url.render_as_string(hide_password=False)),
            owner_url=SecretStr(self.owner_url.render_as_string(hide_password=False)),
        )
        return JessSettings.load().model_copy(update={"database": database})

    def owner_connection(self) -> psycopg.Connection:
        return psycopg.connect(libpq(self.owner_url), autocommit=True)


def libpq(url: URL) -> str:
    return url.set(drivername="postgresql").render_as_string(hide_password=False)


def migrate(url: URL, revision: str, *, down: bool = False) -> None:
    engine = create_engine(
        sqlalchemy_url(SecretStr(url.render_as_string(hide_password=False))), poolclass=pool.NullPool
    )
    with engine.begin() as connection:
        config = migration_config()
        config.attributes["connection"] = connection
        (command.downgrade if down else command.upgrade)(config, revision)
    engine.dispose()


def _new_name() -> str:
    return f"jess_test_{uuid.uuid4().hex}"


def scratch(server_url: URL, name: str) -> ScratchDatabase:
    return ScratchDatabase(
        admin_url=server_url.set(database=name),
        owner_url=server_url.set(username=OWNER, password=OWNER_PASSWORD, database=name),
        app_url=server_url.set(username=APP, password=APP_PASSWORD, database=name),
    )


def create(server_url: URL, *, template: str | None = None) -> str:
    """The name of a new database owned by the owner account, a copy of the template."""
    name = _new_name()
    with psycopg.connect(libpq(server_url), autocommit=True) as admin:
        # Copying the files takes a third less CPU than logging each page, unless the server then syncs every one to disk
        synced = admin.execute("SHOW fsync").fetchone() != ("off",)
        admin.execute(
            sql.SQL("CREATE DATABASE {} OWNER {} TEMPLATE {} STRATEGY {}").format(
                sql.Identifier(name),
                sql.Identifier(OWNER),
                sql.Identifier(template or "template1"),
                sql.SQL("WAL_LOG" if synced else "FILE_COPY"),
            )
        )
        # PostgreSQL copies everything but the grants on the database itself, which the migrations change
        if template:
            admin.execute(
                "UPDATE pg_database SET datacl = (SELECT datacl FROM pg_database WHERE datname = %s) WHERE datname = %s",
                (template, name),
            )
    return name


def drop(server_url: URL, name: str) -> None:
    with psycopg.connect(libpq(server_url), autocommit=True) as admin:
        admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


def _migrated_rows(connection: psycopg.Connection) -> list[str]:
    """The tables the migrations wrote rows in, in a database nothing else wrote to."""
    return [table for (table,) in connection.execute(_TABLES).fetchall()]


def _as_migrated(connection: psycopg.Connection, seeded: list[str]) -> list[object]:
    """What must be the same for a database to be given again: its schema, its rights and the migrations' rows."""
    catalogs = sql.SQL(" UNION ALL ").join(
        sql.SQL("SELECT {}, count(*), max(xmin::text::bigint) FROM {}").format(name, sql.Identifier(name))
        for name in _CATALOGS
    )
    rows = [
        connection.execute(sql.SQL("SELECT t::text FROM {} t ORDER BY 1").format(sql.Identifier(table))).fetchall()
        for table in seeded
    ]
    return [sorted(connection.execute(catalogs).fetchall()), connection.execute(_DATABASE).fetchone(), rows]


def _clear(connection: psycopg.Connection, seeded: list[str]) -> None:
    """Delete every row but the migrations', as a superuser, with no trigger or foreign key acting on it."""
    written = [table for table in _migrated_rows(connection) if table not in seeded]
    with connection.transaction():
        connection.execute("SET LOCAL session_replication_role = replica")
        for table in written:
            connection.execute(sql.SQL("DELETE FROM {}").format(sql.Identifier(table)))
        connection.execute(_RESTART)


def _end_sessions(admin: psycopg.Connection, name: str) -> None:
    """End what a test left connected to the database, and wait for it."""
    admin.execute("SELECT pg_terminate_backend(pid, 5000) FROM pg_stat_activity WHERE datname = %s", (name,))


class MigratedDatabases:
    """
    Databases at the latest revision, each given to one test at a time, as a copy of one migrated once for the run.

    Replaying every migration is slow, and so is a copy, a thousand files: a test's database is cleared and given again,
    for a third of the CPU. One in which a test changed the schema, the rights or the migrations' rows is dropped.
    """

    def __init__(self, server_url: URL) -> None:
        self._server_url = server_url
        self._template = create(server_url)
        migrate(scratch(server_url, self._template).owner_url, "head")
        with self._connected(self._template) as connection:
            self._seeded = _migrated_rows(connection)
            self._migrated = _as_migrated(connection, self._seeded)
        # Those cleared, with how many tests had each
        self._spare: list[tuple[str, int]] = []

    def _connected(self, name: str) -> psycopg.Connection:
        return psycopg.connect(libpq(self._server_url.set(database=name)), autocommit=True)

    @contextmanager
    def given(self) -> Iterator[ScratchDatabase]:
        name, tests = self._spare.pop() if self._spare else (create(self._server_url, template=self._template), 0)
        yield scratch(self._server_url, name)
        if tests + 1 < _TESTS_PER_DATABASE and (cleared := self._cleared(name)):
            self._spare.append((cleared, tests + 1))
        else:
            drop(self._server_url, name)

    def _cleared(self, name: str) -> str | None:
        """Its new name, which nothing the test left behind knows. None: the test changed more than rows."""
        with psycopg.connect(libpq(self._server_url), autocommit=True) as admin:
            _end_sessions(admin, name)
            with self._connected(name) as connection:
                if _as_migrated(connection, self._seeded) != self._migrated:
                    return None
                _clear(connection, self._seeded)
            _end_sessions(admin, name)
            new = _new_name()
            admin.execute(sql.SQL("ALTER DATABASE {} RENAME TO {}").format(sql.Identifier(name), sql.Identifier(new)))
        return new

    def close(self) -> None:
        for name in (self._template, *(name for name, _ in self._spare)):
            drop(self._server_url, name)
