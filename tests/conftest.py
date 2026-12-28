"""
Fixtures. Database tests run on a real PostgreSQL, one database per test: a copy of one migrated once.

The server is either:

- by default, a throwaway server the tests start from PostgreSQL's binaries (`pg_ctl` found through `pg_config`,
  `PATH` or the Windows install folder), so an installed PostgreSQL is enough, without Docker;
- with `JESS_TEST_DATABASE_URL`, a superuser URL, on that server instead, such as the one of compose.dev.yaml, in one
  process (`-n 0`).
"""

import gc
import os
import uuid
from collections.abc import AsyncIterator, Iterator, Mapping
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient
from pytest_postgresql import factories
from sqlalchemy import URL, insert, make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.util import LRUCache

from jess.api import main
from jess.api.guard import CSRF_HEADER, CSRF_VALUE
from jess.api.main import create_app
from jess.api.sessions import SESSION_COOKIE, create_session
from jess.db.access_tables import Passkey
from jess.db.database import Database
from jess.db.user import create_user, require_user
from jess.settings import JessSettings
from shared.core.event_loop import new_event_loop
from tests.costs_once import plain_tracebacks, vaults_not_waiting_for_the_disk
from tests.databases import MigratedDatabases, ScratchDatabase, create, drop, libpq, scratch

ROOT = Path(__file__).parents[1]
ROLES_SQL = ROOT / "dev" / "postgres" / "10-roles.sql"
# Jess's address in tests/config.yaml: the API's clients are there, and send it as their writes' Origin
ADDRESS = "https://jess.test"

# Its data is thrown away and its databases live for one test: nothing to compile queries for, tidy up, or recover
_THROWAWAY = "-c jit=off -c autovacuum=off -c full_page_writes=off -c synchronous_commit=off"
postgresql_proc = factories.postgresql_proc(port=None, postgres_options=_THROWAWAY)


def pytest_configure(config: pytest.Config) -> None:
    """
    Refuse several processes on one server.

    The event log waits for every transaction before an event, and PostgreSQL counts those of the whole
    server (`jess.db.events`): one process's transactions would hold back another's events.
    """
    if os.environ.get("JESS_TEST_DATABASE_URL") and config.getoption("numprocesses", None):
        msg = "The tests can't share the server of JESS_TEST_DATABASE_URL: add -n 0"
        raise pytest.UsageError(msg)


def pytest_asyncio_loop_factories(config: pytest.Config, item: pytest.Item) -> Mapping[str, object]:  # noqa: ARG001
    """Async tests run on the loop Jess runs on, which psycopg needs on Windows."""
    return {"selector": new_event_loop}


@pytest.fixture(scope="session", autouse=True)
def routes_worked_out_once() -> Iterator[None]:
    """
    Every app of a run shares its routes: they depend on the code alone, and a request brings its own app.

    FastAPI works them all out again at each new app's first request, 0.3 seconds of CPU in most tests of the API.
    """
    first = FastAPI()
    main.add_routes(first)
    # Without the first app's own, such as /docs
    own = len(FastAPI().router.routes)

    def add_routes(app: FastAPI) -> None:
        app.router.routes.extend(first.router.routes[own:])
        app.exception_handlers.update(first.exception_handlers)

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(main, "add_routes", add_routes)
        yield


class _CompiledSql(LRUCache[Any, Any]):
    """What SQLAlchemy keeps of each statement, without the engine's own dialect in its key: every engine's is the same."""

    def get(self, key: Any, default: Any = None) -> Any:  # noqa: ANN401
        return super().get(key[1:], default)

    def __setitem__(self, key: Any, value: Any) -> None:  # noqa: ANN401
        super().__setitem__(key[1:], value)


@pytest.fixture(scope="session", autouse=True)
def code_left_out_of_collections() -> None:
    """What importing the code and collecting the tests made stays for the whole run: never look through it again."""
    gc.collect()
    gc.freeze()
    gc.set_threshold(20_000, 20)


@pytest.fixture(scope="session", autouse=True)
def sql_compiled_once() -> Iterator[None]:
    """
    Every engine of a run shares its compiled SQL, as every transaction of the app's one engine does.

    Each test has an engine of its own, which would compile all its statements again.
    """
    compiled = _CompiledSql(5000)

    def create(*args: Any, **options: Any) -> AsyncEngine:  # noqa: ANN401
        engine = create_async_engine(*args, **options)
        engine.sync_engine.update_execution_options(compiled_cache=compiled)
        return engine

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr("jess.db.database.create_async_engine", create)
        yield


@pytest.fixture(scope="session", autouse=True)
def costs_once() -> Iterator[None]:
    """What every test would pay for again, and none is about (`tests.costs_once`)."""
    with pytest.MonkeyPatch.context() as patched:
        vaults_not_waiting_for_the_disk(patched)
        plain_tracebacks()
        yield


@pytest.fixture(scope="session")
def server_url(request: pytest.FixtureRequest) -> URL:
    """A superuser URL to the PostgreSQL server the tests use, with the accounts of dev/postgres/10-roles.sql."""
    if configured := os.environ.get("JESS_TEST_DATABASE_URL"):
        url = make_url(configured)
    else:
        proc = request.getfixturevalue("postgresql_proc")
        url = URL.create("postgresql", proc.user, proc.password or None, proc.host, proc.port, "postgres")
    with psycopg.connect(libpq(url), autocommit=True) as connection:
        connection.execute(ROLES_SQL.read_bytes())
    return url


@pytest.fixture
def empty_database(server_url: URL) -> Iterator[ScratchDatabase]:
    """A new database owned by the owner account, with no migration applied, dropped after the test."""
    name = create(server_url)
    yield scratch(server_url, name)
    drop(server_url, name)


@pytest.fixture(scope="session")
def migrated_databases(server_url: URL) -> Iterator[MigratedDatabases]:
    databases = MigratedDatabases(server_url)
    yield databases
    databases.close()


@pytest.fixture
def migrated_database(migrated_databases: MigratedDatabases) -> Iterator[ScratchDatabase]:
    """A database at the latest revision with no row of another test, as a new copy of the migrated one is."""
    with migrated_databases.given() as database:
        yield database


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
