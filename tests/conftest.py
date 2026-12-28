"""
Fixtures. Database tests run on a real PostgreSQL, each on a database as new.

It is a copy of one migrated once, emptied between tests (`tests.emptying`).

The server is either:

- by default, a throwaway server the tests start from PostgreSQL's binaries (`pg_ctl` found through `pg_config`,
  `PATH` or the Windows install folder), so an installed PostgreSQL is enough, without Docker;
- with `JESS_TEST_DATABASE_URL`, a superuser URL, on that server instead, such as the one of compose.dev.yaml, in one
  process (`-n 0`).
"""

import gc
import os
import sqlite3
import uuid
from collections.abc import AsyncIterator, Callable, Iterator, Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg
import pytest
import structlog
from alembic import command
from httpx2 import ASGITransport, AsyncClient
from psycopg import sql
from pydantic import SecretStr
from pytest_postgresql import factories
from sqlalchemy import URL, create_engine, insert, make_url, pool
from sqlalchemy.ext.asyncio import AsyncSession

from jess.api import main
from jess.api.guard import CSRF_HEADER, CSRF_VALUE
from jess.api.main import create_app
from jess.api.sessions import SESSION_COOKIE, create_session
from jess.db.access_tables import Passkey
from jess.db.database import Database, sqlalchemy_url
from jess.db.user import create_user, require_user
from jess.migrate import migration_config
from jess.settings import JessSettings
from shared.core.config import DatabaseSettings
from shared.core.event_loop import new_event_loop
from shared.core.logging import configure_logging
from tests.emptying import Fresh, emptied, look
from tests.shared_routes import shared_routes

ROOT = Path(__file__).parents[1]
ROLES_SQL = ROOT / "dev" / "postgres" / "10-roles.sql"
# The passwords of dev/postgres/10-roles.sql
OWNER = "jess_owner"
OWNER_PASSWORD = "jess_owner_dev"  # noqa: S105
APP = "jess_app"
APP_PASSWORD = "jess_app_dev"  # noqa: S105
# Jess's address in tests/config.yaml: the API's clients are there, and send it as their writes' Origin
ADDRESS = "https://jess.test"

# Without autovacuum, a query is planned the same however long its database has been used (`tests.emptying`)
postgresql_proc = factories.postgresql_proc(port=None, postgres_options="-c autovacuum=off")


def pytest_configure(config: pytest.Config) -> None:
    """
    Refuse several processes on one server.

    The event log waits for every transaction before an event, and PostgreSQL counts those of the whole
    server (`jess.db.events`): one process's transactions would hold back another's events.
    """
    if os.environ.get("JESS_TEST_DATABASE_URL") and config.getoption("numprocesses", None):
        msg = "The tests can't share the server of JESS_TEST_DATABASE_URL: add -n 0"
        raise pytest.UsageError(msg)


def pytest_collection_finish() -> None:
    """Leave the modules and the collected tests, which stay to the end, out of each garbage collection."""
    gc.collect()
    gc.freeze()
    gc.set_threshold(20_000, 20)


@pytest.fixture(scope="session", autouse=True)
def vaults_not_waiting_for_the_disk() -> Iterator[None]:
    """SQLite's files reach the disk when they may, as those of the tests' PostgreSQL: none outlives a power cut."""
    connect = sqlite3.connect

    def connected(*args: Any, **kwargs: Any) -> sqlite3.Connection:  # noqa: ANN401
        connection = connect(*args, **kwargs)
        connection.execute("PRAGMA synchronous = OFF")
        return connection

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(sqlite3, "connect", connected)
        yield


def pytest_asyncio_loop_factories(config: pytest.Config, item: pytest.Item) -> Mapping[str, object]:  # noqa: ARG001
    """Async tests run on the loop Jess runs on, which psycopg needs on Windows."""
    return {"selector": new_event_loop}


@pytest.fixture(scope="session", autouse=True)
def tracebacks_not_drawn() -> None:
    """The log's tracebacks are plain text: drawn as in a developer's console, each took up to a second of CPU."""
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(structlog.dev, "RichTracebackFormatter", lambda **_: structlog.dev.plain_traceback)
        # Once per process: the apps the tests make keep it
        configure_logging(JessSettings.load())


@pytest.fixture(scope="session", autouse=True)
def routes_worked_out_once() -> Iterator[None]:
    """
    Every app of a run shares its routes: they depend on the code alone, and a request brings its own app.

    FastAPI works them all out again at each new app's first request, 0.3 seconds of CPU in most tests of the API.
    """
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(main, "add_routes", shared_routes())
        yield


@pytest.fixture(scope="session")
def server_url(request: pytest.FixtureRequest) -> URL:
    """A superuser URL to the PostgreSQL server the tests use, with the accounts of dev/postgres/10-roles.sql."""
    if configured := os.environ.get("JESS_TEST_DATABASE_URL"):
        url = make_url(configured)
    else:
        proc = request.getfixturevalue("postgresql_proc")
        url = URL.create("postgresql", proc.user, proc.password or None, proc.host, proc.port, "postgres")
    with psycopg.connect(_libpq(url), autocommit=True) as connection:
        connection.execute(ROLES_SQL.read_bytes())
    return url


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
        return psycopg.connect(_libpq(self.owner_url), autocommit=True)


def _libpq(url: URL) -> str:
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


@contextmanager
def _scratch_database(server_url: URL, *, template: str | None = None) -> Iterator[ScratchDatabase]:
    """A new database owned by the owner account, a copy of the template, dropped at the end."""
    name = f"jess_test_{uuid.uuid4().hex}"
    with psycopg.connect(_libpq(server_url), autocommit=True) as admin:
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
    yield ScratchDatabase(
        admin_url=server_url.set(database=name),
        owner_url=server_url.set(username=OWNER, password=OWNER_PASSWORD, database=name),
        app_url=server_url.set(username=APP, password=APP_PASSWORD, database=name),
    )
    with psycopg.connect(_libpq(server_url), autocommit=True) as admin:
        admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def empty_database(server_url: URL) -> Iterator[ScratchDatabase]:
    """A new database owned by the owner account, with no migration applied, dropped after the test."""
    with _scratch_database(server_url) as database:
        yield database


@pytest.fixture(scope="session")
def migrated_template(server_url: URL) -> Iterator[str]:
    """The name of a database migrated once for the run, only ever copied: replaying every migration is slow."""
    with _scratch_database(server_url) as database:
        migrate(database.owner_url, "head")
        assert database.owner_url.database is not None
        yield database.owner_url.database


@dataclass
class _Copy:
    """A copy of the template, for one test after another as long as it can be emptied (`tests.emptying`)."""

    database: ScratchDatabase
    fresh: Fresh
    usable: bool = True


@pytest.fixture(scope="session")
def copies(server_url: URL, migrated_template: str) -> Iterator[Callable[[], _Copy]]:
    """The database for the next test: the last one's, or a new copy when it can't be emptied."""
    with ExitStack() as last:
        copy: _Copy | None = None

        def for_a_test() -> _Copy:
            nonlocal copy
            if copy is None or not copy.usable:
                last.pop_all().close()
                database = last.enter_context(_scratch_database(server_url, template=migrated_template))
                with psycopg.connect(_libpq(database.admin_url), autocommit=True) as admin:
                    copy = _Copy(database, look(admin))
            return copy

        yield for_a_test


@pytest.fixture
def migrated_database(copies: Callable[[], _Copy]) -> Iterator[ScratchDatabase]:
    """A database at the latest revision, as new."""
    copy = copies()
    copy.usable, database = False, copy.database
    yield database
    with psycopg.connect(_libpq(database.admin_url), autocommit=True) as admin:
        copy.usable = emptied(admin, copy.fresh)


@pytest.fixture
def settings(migrated_database: ScratchDatabase) -> JessSettings:
    return migrated_database.settings()


@pytest.fixture
async def database(settings: JessSettings, tmp_path: Path) -> AsyncIterator[Database]:
    """The app account's database, as the API and the worker have it, with a data folder of its own by default."""
    database = Database(settings.database, settings.data.root or tmp_path / "dätä of jess")
    yield database
    await database.close()


@pytest.fixture
async def user_id(database: Database) -> uuid.UUID:
    """The instance's user, created in the database."""
    async with database.transaction() as session:
        return await create_user(session)


def write_headers(key: str | None = None) -> dict[str, str]:
    """
    The headers of a write under /api, as a browser on Jess's page sends them.

    Its origin, the CSRF header and an idempotency key, new unless given.
    """
    return {"Origin": ADDRESS, CSRF_HEADER: CSRF_VALUE, "Idempotency-Key": key or str(uuid.uuid4())}


async def signed_in_token(session: AsyncSession) -> str:
    """A session for the transaction's user, opened by a passkey stored for it, as signing in would."""
    passkey_id = uuid.uuid7()
    await session.execute(
        insert(Passkey).values(
            id=passkey_id,
            user_id=await require_user(session),
            credential_id=uuid.uuid4().bytes,
            public_key=b"public key",
            sign_count=0,
            transports=[],
            aaguid=uuid.UUID(int=0),
            multi_device=False,
            backed_up=False,
        )
    )
    return await create_session(session, passkey_id)


@pytest.fixture
async def api(settings: JessSettings, database: Database, user_id: uuid.UUID) -> AsyncIterator[AsyncClient]:
    """A client of the API, signed in as the user, over HTTPS so the Secure cookie is sent."""
    async with database.transaction(user_id=user_id) as session:
        token = await signed_in_token(session)
    app = create_app(settings)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url=ADDRESS, cookies={SESSION_COOKIE: token}) as client:
        yield client
    await app.state.database.close()
