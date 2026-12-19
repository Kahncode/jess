import socket
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import URL

from jess.api.main import create_app
from jess.db.database import Database
from jess.settings import JessSettings
from jess.worker.tick import record_tick
from shared.core.config import DatabaseSettings
from tests.conftest import ScratchDatabase


async def call(app: FastAPI, method: str, path: str) -> tuple[int, dict | None]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.request(method, path)
    await app.state.database.close()
    return response.status_code, response.json() if response.content else None


@pytest.fixture
def unreachable_settings(settings: JessSettings) -> Iterator[JessSettings]:
    """The settings, with the database on a local port that refuses connections: bound by the test, never listening."""
    with socket.socket() as bound:
        bound.bind(("127.0.0.1", 0))
        port = bound.getsockname()[1]
        url = URL.create("postgresql", "jess_app", "unused", "127.0.0.1", port, "jess")
        database = DatabaseSettings(url=SecretStr(url.render_as_string(hide_password=False)))
        yield settings.model_copy(update={"database": database})


@pytest.fixture
def stale_tick(migrated_database: ScratchDatabase, settings: JessSettings) -> None:
    """A tick older than the stale limit."""
    age = settings.worker.stale_after_seconds + 1
    with migrated_database.owner_connection() as connection:
        connection.execute(
            "INSERT INTO worker_ticks (worker, ticked_at) VALUES ('worker', now() - make_interval(secs => %s))", [age]
        )


@pytest.mark.parametrize("method", ["GET", "HEAD"])
async def test_health_answers_without_the_database(unreachable_settings: JessSettings, method: str) -> None:
    status, _ = await call(create_app(unreachable_settings), method, "/health")
    assert status == 200


async def test_health_gives_the_version_and_commit(unreachable_settings: JessSettings) -> None:
    build = unreachable_settings.model_copy(update={"app_version": "1.2.3-rc.1", "app_commit": "0123abc"})
    _, body = await call(create_app(build), "GET", "/health")
    assert body == {"status": "ok", "version": "1.2.3-rc.1", "commit": "0123abc"}


async def test_ready_when_the_worker_ticked(database: Database, settings: JessSettings) -> None:
    await record_tick(database)
    status, body = await call(create_app(settings), "GET", "/ready")
    assert (status, body and body["database"], body and body["worker"]) == (200, "ok", "ok")


@pytest.mark.parametrize("tick", ["never", "stale"])
async def test_not_ready_without_a_recent_tick(
    request: pytest.FixtureRequest, settings: JessSettings, tick: str
) -> None:
    if tick == "stale":
        request.getfixturevalue("stale_tick")
    status, body = await call(create_app(settings), "GET", "/ready")
    assert (status, body and body["database"], body and body["worker"]) == (503, "ok", "stale")


async def test_not_ready_without_the_database(unreachable_settings: JessSettings) -> None:
    status, body = await call(create_app(unreachable_settings), "GET", "/ready")
    assert (status, body) == (503, {"database": "unavailable", "worker": "unknown", "seconds_since_worker_tick": None})
