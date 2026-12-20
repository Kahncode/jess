"""
Signing in (tech §1.9), through the API, with a virtual authenticator.

A setup code creates a passkey that then signs in elsewhere; answers replayed or made for another origin are refused;
removing a passkey signs out its devices, never the last one; signing out ends the session on the server.
"""

import asyncio
import hashlib
import time
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient, Response

from jess.access.devices import LastPasskeyError, list_passkeys, remove_passkey
from jess.access.setup_codes import create_setup_code
from jess.api.main import create_app
from jess.api.sessions import SESSION_COOKIE
from jess.db.database import Database
from jess.settings import JessSettings
from tests.authenticator import Authenticator
from tests.conftest import ADDRESS, ScratchDatabase, signed_in_token, write_headers

ELSEWHERE = "https://jess.example.com"


@pytest.fixture
async def app(settings: JessSettings) -> AsyncIterator[FastAPI]:
    app = create_app(settings)
    yield app
    await app.state.database.close()


def browser(app: FastAPI, token: str | None = None) -> AsyncClient:
    cookies = {SESSION_COOKIE: token} if token else None
    return AsyncClient(transport=ASGITransport(app=app), base_url=ADDRESS, cookies=cookies)


async def new_code(database: Database) -> str:
    async with database.transaction() as session:
        return await create_setup_code(session)


async def set_up(device: AsyncClient, authenticator: Authenticator, code: str, origin: str = ADDRESS) -> Response:
    ceremony = (await device.post("/api/setup/options", headers=write_headers())).json()
    credential = authenticator.create(ceremony["options"], origin)
    body = {"challenge_id": ceremony["challenge_id"], "setup_code": code, "credential": credential}
    return await device.post("/api/setup", json=body, headers=write_headers())


async def sign_in(device: AsyncClient, authenticator: Authenticator, origin: str = ADDRESS) -> dict[str, Any]:
    """The answer signing in sent, after sending it."""
    ceremony = (await device.post("/api/sign-in/options", json={}, headers=write_headers())).json()
    body = {"challenge_id": ceremony["challenge_id"], "credential": authenticator.get(ceremony["options"], origin)}
    await device.post("/api/sign-in", json=body, headers=write_headers())
    return body


async def add_passkey(device: AsyncClient, authenticator: Authenticator) -> str:
    ceremony = (await device.post("/api/passkeys/options", headers=write_headers())).json()["value"]
    body = {"challenge_id": ceremony["challenge_id"], "credential": authenticator.create(ceremony["options"], ADDRESS)}
    added = await device.post("/api/passkeys", json=body, headers=write_headers())
    assert added.status_code == 200, added.text
    return added.json()["value"]


async def signed_in(device: AsyncClient) -> bool:
    return (await device.get("/api/session")).status_code == 200


async def test_a_setup_code_creates_a_passkey_that_signs_in_on_a_second_device(
    app: FastAPI, database: Database
) -> None:
    phone = Authenticator()
    async with browser(app) as first, browser(app) as second:
        created = await set_up(first, phone, await new_code(database))
        assert created.status_code == 200, created.text
        assert await signed_in(first)

        await sign_in(second, phone)
        assert await signed_in(second)
        listed = (await second.get("/api/devices")).json()
        assert [device["current"] for device in listed] == [True, False]
        assert len((await second.get("/api/passkeys")).json()) == 1

        # Another code, as the installer prints when it runs again, leaves the passkey working
        await new_code(database)
        async with browser(app) as third:
            await sign_in(third, phone)
            assert await signed_in(third)


async def test_the_setup_code_is_stored_only_as_its_hash_and_never_logged(
    app: FastAPI, database: Database, migrated_database: ScratchDatabase, caplog: pytest.LogCaptureFixture
) -> None:
    code = await new_code(database)
    caplog.set_level("DEBUG")
    async with browser(app) as device:
        assert (await set_up(device, Authenticator(), code)).status_code == 200

    assert "/api/setup" in caplog.text
    assert code not in caplog.text
    assert code.replace("-", "") not in caplog.text
    with migrated_database.owner_connection() as owner:
        code_hash, row = owner.execute("SELECT code_hash, to_jsonb(c)::text FROM setup_codes c").fetchone() or (b"", "")
    assert code_hash == hashlib.sha256(code.replace("-", "").encode()).digest()
    assert code.replace("-", "") not in row
    # The app account reaches it only through its two functions
    app_url = migrated_database.app_url.render_as_string(hide_password=False)
    with psycopg.connect(app_url) as app_account, pytest.raises(psycopg.errors.InsufficientPrivilege):
        app_account.execute("SELECT code_hash FROM setup_codes")


async def test_five_wrong_codes_lock_it_even_for_the_right_one(app: FastAPI, database: Database) -> None:
    code = await new_code(database)
    async with browser(app) as device:
        wrong = [(await set_up(device, Authenticator(), "ZZZZ-ZZZZ")).json()["error"] for _ in range(5)]
        right = await set_up(device, Authenticator(), code)
    assert wrong == ["setup_code_refused"] * 4 + ["setup_code_locked"]
    assert (right.status_code, right.json()["error"]) == (400, "setup_code_locked")


async def test_a_replayed_answer_is_refused(app: FastAPI, database: Database) -> None:
    phone = Authenticator()
    async with browser(app) as first, browser(app) as second:
        await set_up(first, phone, await new_code(database))
        answer = await sign_in(second, phone)
        replayed = await second.post("/api/sign-in", json=answer, headers=write_headers())
    assert (replayed.status_code, replayed.json()["error"]) == (401, "passkey_refused")


async def test_an_answer_made_for_another_origin_is_refused(app: FastAPI, database: Database) -> None:
    phone = Authenticator()
    code = await new_code(database)
    async with browser(app) as first, browser(app) as second:
        elsewhere = await set_up(first, Authenticator(), code, origin=ELSEWHERE)
        # Refused before the code was tried: it still works
        created = await set_up(first, phone, code)
        await sign_in(second, phone, origin=ELSEWHERE)
        assert not await signed_in(second)
    assert (elsewhere.status_code, elsewhere.json()["error"]) == (400, "passkey_refused")
    assert created.status_code == 200


async def test_removing_a_passkey_signs_out_its_devices_and_the_last_one_stays(
    app: FastAPI, database: Database
) -> None:
    laptop, key = Authenticator(), Authenticator()
    async with browser(app) as first, browser(app) as second:
        await set_up(first, laptop, await new_code(database))
        laptop_passkey = (await first.get("/api/session")).json()["passkey_id"]
        key_passkey = await add_passkey(first, key)
        await sign_in(second, key)

        removed = await second.delete(f"/api/passkeys/{laptop_passkey}", headers=write_headers())
        assert removed.status_code == 200
        assert not await signed_in(first)

        last = await second.delete(f"/api/passkeys/{key_passkey}", headers=write_headers())
        assert (last.status_code, last.json()["error"]) == (409, "last_passkey")
        assert await signed_in(second)


async def test_signing_out_ends_the_session_on_the_server(app: FastAPI, database: Database) -> None:
    async with browser(app) as device:
        await set_up(device, Authenticator(), await new_code(database))
        token = device.cookies[SESSION_COOKIE]
        assert (await device.post("/api/sign-out", headers=write_headers())).status_code == 200
    async with browser(app, token) as same_token:
        assert not await signed_in(same_token)


async def remove(database: Database, user_id: UUID, passkey_id: UUID) -> None:
    async with database.transaction(user_id=user_id) as session:
        await remove_passkey(session, passkey_id)


async def until_a_removal_waits(database: ScratchDatabase) -> None:
    """Until a transaction waits for the lock another's removal holds, or fail after 5 seconds."""
    deadline = time.monotonic() + 5
    with database.owner_connection() as owner:
        while not owner.execute("SELECT 1 FROM pg_locks WHERE locktype = 'advisory' AND NOT granted").fetchone():
            assert time.monotonic() < deadline, "the second removal didn't wait for the first"
            await asyncio.sleep(0.01)


async def test_two_removals_sent_together_leave_the_last_passkey(
    database: Database, user_id: UUID, migrated_database: ScratchDatabase
) -> None:
    async with database.transaction(user_id=user_id) as session:
        await signed_in_token(session)
        await signed_in_token(session)
        first_id, second_id = [passkey.id for passkey in await list_passkeys(session)]

    async with database.transaction(user_id=user_id) as session:
        await remove_passkey(session, first_id)
        # The second sees the first's passkey still there until the first commits: it must wait, then count again
        second = asyncio.create_task(remove(database, user_id, second_id))
        await until_a_removal_waits(migrated_database)
    with pytest.raises(LastPasskeyError):
        await asyncio.wait_for(second, timeout=5)
    async with database.transaction(user_id=user_id) as session:
        assert [passkey.id for passkey in await list_passkeys(session)] == [second_id]
