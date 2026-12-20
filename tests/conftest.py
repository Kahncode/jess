"""
Fixtures. Database tests run on a real PostgreSQL, one fresh database per test.

The server is either:

- by default, a throwaway server the tests start from PostgreSQL's binaries (`pg_ctl` found through `pg_config`,
  `PATH` or the Windows install folder), so an installed PostgreSQL is enough, without Docker;
- with `JESS_TEST_DATABASE_URL`, a superuser URL, on that server instead, such as the one of compose.dev.yaml.
"""

import os
import uuid
from collections.abc import AsyncIterator, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

import psycopg
import pytest
from alembic import command
from httpx2 import ASGITransport, AsyncClient
from psycopg import sql
from pydantic import SecretStr
from pytest_postgresql import factories
from sqlalchemy import URL, create_engine, make_url, pool

from jess.api.guard import CSRF_HEADER, CSRF_VALUE
from jess.api.main import create_app
from jess.api.sessions import SESSION_COOKIE, create_session
from jess.db.database import Database, sqlalchemy_url
from jess.db.user import create_user
from jess.migrate import migration_config
from jess.settings import JessSettings
from shared.core.config import DatabaseSettings
from shared.core.event_loop import new_event_loop

ROOT = Path(__file__).parents[1]
ROLES_SQL = ROOT / "dev" / "postgres" / "10-roles.sql"
# The passwords of dev/postgres/10-roles.sql
OWNER = "jess_owner"
OWNER_PASSWORD = "jess_owner_dev"  # noqa: S105
APP = "jess_app"
APP_PASSWORD = "jess_app_dev"  # noqa: S105

postgresql_proc = factories.postgresql_proc(port=None)


def pytest_asyncio_loop_factories(config: pytest.Config, item: pytest.Item) -> Mapping[str, object]:  # noqa: ARG001
    """Async tests run on the loop Jess runs on, which psycopg needs on Windows."""
    return {"selector": new_event_loop}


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


@pytest.fixture
def empty_database(server_url: URL) -> Iterator[ScratchDatabase]:
    """A new database owned by the owner account, with no migration applied, dropped after the test."""
    name = f"jess_test_{uuid.uuid4().hex}"
    with psycopg.connect(_libpq(server_url), autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(name), sql.Identifier(OWNER)))
    database = ScratchDatabase(
        admin_url=server_url.set(database=name),
        owner_url=server_url.set(username=OWNER, password=OWNER_PASSWORD, database=name),
        app_url=server_url.set(username=APP, password=APP_PASSWORD, database=name),
    )
    yield database
    with psycopg.connect(_libpq(server_url), autocommit=True) as admin:
        admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def migrated_database(empty_database: ScratchDatabase) -> ScratchDatabase:
    """A new database, migrated to the latest revision."""
    migrate(empty_database.owner_url, "head")
    return empty_database


@pytest.fixture
def settings(migrated_database: ScratchDatabase) -> JessSettings:
    return migrated_database.settings()


@pytest.fixture
async def database(settings: JessSettings) -> AsyncIterator[Database]:
    """The app account's database, as the API and the worker have it."""
    database = Database(settings.database)
    yield database
    await database.close()


@pytest.fixture
async def user_id(database: Database) -> uuid.UUID:
    """The instance's user, created in the database."""
    async with database.transaction() as session:
        return await create_user(session)


def write_headers(key: str | None = None) -> dict[str, str]:
    """The headers of a write under /api: the CSRF header and an idempotency key, new unless given."""
    return {CSRF_HEADER: CSRF_VALUE, "Idempotency-Key": key or str(uuid.uuid4())}


@pytest.fixture
async def api(settings: JessSettings, database: Database, user_id: uuid.UUID) -> AsyncIterator[AsyncClient]:
    """A client of the API, signed in as the user, over HTTPS so the Secure cookie is sent."""
    async with database.transaction(user_id=user_id) as session:
        token = await create_session(session)
    app = create_app(settings)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="https://test", cookies={SESSION_COOKIE: token}) as client:
        yield client
    await app.state.database.close()
