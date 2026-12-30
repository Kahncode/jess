"""Every route under /api needs a sign-in session unless declared public, and every write the CSRF header."""

import hashlib
from collections.abc import AsyncIterator
from uuid import UUID

import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient
from starlette.responses import Response

from jess.api import captured, guard
from jess.api.guard import CSRF_HEADER, public
from jess.api.main import create_app
from jess.api.sessions import SESSION_COOKIE, set_session_cookie
from jess.db.database import Database
from jess.settings import JessSettings
from tests.conftest import ADDRESS, ScratchDatabase, signed_in_token, write_headers


@pytest.fixture
async def app(settings: JessSettings) -> AsyncIterator[FastAPI]:
    """The API, with routes added as a later feature would add them."""
    app = create_app(settings)

    @app.get("/api/tests/private")
    async def read_private() -> str:
        return "private"

    @app.post("/api/tests/private")
    async def write_private() -> str:
        return "written"

    @app.get("/api/tests/public")
    @public
    async def read_public() -> str:
        return "public"

    @app.post("/api/tests/public")
    @public
    async def write_public() -> str:
        return "public"

    yield app
    await app.state.database.close()


@pytest.fixture
async def token(database: Database, user_id: UUID) -> str:
    async with database.transaction(user_id=user_id) as session:
        return await signed_in_token(session)


def client(app: FastAPI, token: str | None = None) -> AsyncClient:
    cookies = {SESSION_COOKIE: token} if token else None
    return AsyncClient(transport=ASGITransport(app=app), base_url=ADDRESS, cookies=cookies)


@pytest.mark.parametrize("signed_in", [False, True])
async def test_a_new_route_needs_a_session_unless_it_is_public(app: FastAPI, token: str, *, signed_in: bool) -> None:
    async with client(app, token if signed_in else None) as api:
        read = await api.get("/api/tests/private")
        written = await api.post("/api/tests/private", headers=write_headers())
        opened = await api.get("/api/tests/public")

    expected = 200 if signed_in else 401
    assert (read.status_code, written.status_code, opened.status_code) == (expected, expected, 200)


async def test_a_write_without_the_csrf_header_is_refused(app: FastAPI, token: str) -> None:
    headers = write_headers()
    del headers[CSRF_HEADER]
    async with client(app, token) as api:
        response = await api.post("/api/tests/private", headers=headers)
    assert (response.status_code, response.json()["error"]) == (403, "csrf")


@pytest.mark.parametrize("origin", [None, "https://elsewhere.example", "http://jess.test"])
async def test_a_write_from_another_origin_is_refused(app: FastAPI, token: str, origin: str | None) -> None:
    headers = write_headers()
    del headers["Origin"]
    if origin:
        headers["Origin"] = origin
    async with client(app, token) as api:
        refused = [await api.post(path, headers=headers) for path in ("/api/tests/private", "/api/tests/public")]
    assert [(r.status_code, r.json()["error"]) for r in refused] == [(403, "origin"), (403, "origin")]


async def test_a_write_without_an_idempotency_key_is_refused(app: FastAPI, token: str) -> None:
    async with client(app, token) as api:
        headers = write_headers()
        del headers["Idempotency-Key"]
        response = await api.post("/api/tests/private", headers=headers)
    assert (response.status_code, response.json()["error"]) == (400, "idempotency_key")


@pytest.mark.parametrize(
    ("sent", "taken"),
    # In times the limit: up to four are heard out, so that a browser sees the answer; the fifth ends it
    [(4, 4), (8, 5)],
)
async def test_a_body_too_large_is_heard_out_but_not_for_ever(
    app: FastAPI, token: str, monkeypatch: pytest.MonkeyPatch, sent: int, taken: int
) -> None:
    limit = app.state.settings.sources.max_file_mb
    monkeypatch.setattr(guard, "MEGABYTE", 1)
    monkeypatch.setattr(guard, "MAX_RECORDING_BYTES", 1)
    monkeypatch.setattr(captured, "_HEARD_OUT", 4 * limit)
    came = 0

    async def body() -> AsyncIterator[bytes]:
        nonlocal came
        for _ in range(sent):
            came += 1
            yield b"a" * limit

    async with client(app, token) as api:
        response = await api.post("/api/tests/private", headers=write_headers(), content=body())
    assert (response.status_code, response.json()["error"], came) == (413, "too_large", taken)


@pytest.mark.parametrize(("idle_days", "status"), [(89, 200), (90, 401)])
async def test_a_session_unused_for_90_days_is_refused(
    app: FastAPI, token: str, migrated_database: ScratchDatabase, idle_days: int, status: int
) -> None:
    with migrated_database.owner_connection() as owner:
        owner.execute("UPDATE sessions SET last_used_at = now() - make_interval(days => %s)", (idle_days,))
    async with client(app, token) as api:
        assert (await api.get("/api/tests/private")).status_code == status


async def test_a_session_token_is_stored_only_as_its_hash(token: str, migrated_database: ScratchDatabase) -> None:
    with migrated_database.owner_connection() as owner:
        stored = owner.execute("SELECT token_hash, to_jsonb(s)::text FROM sessions s").fetchall()
    assert len(stored) == 1
    token_hash, row = stored[0]
    assert token_hash == hashlib.sha256(token.encode()).digest()
    assert token not in row


def test_the_session_cookie_is_http_only_secure_and_strict() -> None:
    response = Response()
    set_session_cookie(response, "token")
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{SESSION_COOKIE}=token;")
    assert {"HttpOnly", "Secure", "SameSite=strict", "Path=/"} <= {part.strip() for part in cookie.split(";")}
