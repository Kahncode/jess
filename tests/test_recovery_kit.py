"""The recovery kit in Jess: the card that stays until it is saved, and a key no route ever answers with (tech §2.8)."""

import base64
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import pytest
from fastapi import FastAPI
from fastapi.routing import iter_route_contexts
from httpx2 import ASGITransport, AsyncClient, Response
from pydantic import SecretStr
from structlog.testing import capture_logs

from jess.api.agent_mcp import MCP_PATH
from jess.api.main import create_app
from jess.api.sessions import SESSION_COOKIE
from jess.db.database import Database
from jess.settings import JessSettings
from jess.worker.secret_events import record_pass
from jess_secrets.api import Proxy
from jess_secrets.callers import PROXY_PATH
from jess_secrets.crypto import new_key
from jess_secrets.vault import Vault
from tests.agent_keys_desk import as_agent, make_key
from tests.conftest import ADDRESS, signed_in_token, write_headers
from tests.items import space
from tests.secrets_service import TOKEN, client_of, details, service


@dataclass
class Jess:
    app: FastAPI
    api: AsyncClient
    vault: Vault
    key: bytes
    database: Database

    async def look(self) -> None:
        """The worker's pass over the vault."""
        await record_pass(self.database, self.app.state.secrets)

    async def cards(self) -> list[dict[str, Any]]:
        return (await self.api.get("/api/decisions")).json()["this_week"]

    async def check(self, code: str) -> Response:
        return await self.api.post("/api/recovery-kit/check", headers=write_headers(), json={"check_code": code})


@pytest.fixture
async def jess(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Jess]:
    async with database.transaction(user_id=user_id) as session:
        token = await signed_in_token(session)
    key = new_key()
    vault = Vault.open(tmp_path / "vault.db", key)
    app = create_app(settings)
    await app.state.secrets.close()
    app.state.secrets = client_of(service(vault), tmp_path)
    async with AsyncClient(transport=ASGITransport(app), base_url=ADDRESS, cookies={SESSION_COOKIE: token}) as client:
        yield Jess(app, client, vault, key, database)
    await app.state.secrets.close()
    await app.state.database.close()


def _code(kit: str) -> str:
    return kit.rsplit(maxsplit=1)[-1]


async def test_the_card_stays_until_the_current_kits_code_is_typed_and_comes_back_with_a_new_version(
    jess: Jess,
) -> None:
    await jess.look()
    await jess.look()
    (card,) = await jess.cards()
    assert (card["kind"], card["version"]) == ("recovery_kit.save", 1)

    # Neither an answer nor a dismissal closes it
    answer = {"version": 1, "answer": {"template": "fill_in", "value": "KXQWPT"}}
    path = f"/api/decisions/{card['id']}"
    answered = await jess.api.post(f"{path}/answer", headers=write_headers(), json=answer)
    dismissed = await jess.api.post(f"{path}/dismiss", headers=write_headers(), json={"version": 1})
    assert [(each.status_code, each.json()["error"]) for each in (answered, dismissed)] == [
        (409, "standing_decision")
    ] * 2

    old, current = jess.vault.write_kit(""), jess.vault.write_kit("")
    wrong = await jess.check(_code(old))
    assert (wrong.status_code, wrong.json()["error"], len(await jess.cards())) == (422, "wrong_code", 1)

    right = await jess.check(_code(current))
    assert (right.status_code, right.json()["value"]["version"], await jess.cards()) == (200, 2, [])
    assert (await jess.api.get("/api/recovery-kit")).json()["saved_at"] is not None
    entries = (await jess.api.get("/api/activity")).json()["entries"]
    assert (entries[0]["actor"], entries[0]["summary"]) == ("you", "Kit version 2 is saved")
    await jess.look()
    assert await jess.cards() == []

    jess.vault.write_kit("")
    await jess.look()
    assert [card["kind"] for card in await jess.cards()] == ["recovery_kit.save"]


async def test_without_the_vault_the_kit_is_unknown_and_the_app_still_answers(jess: Jess) -> None:
    jess.app.state.secrets._token_file = Path("nowhere")  # noqa: SLF001

    unknown = await jess.api.get("/api/recovery-kit")
    refused = await jess.check("KXQWPT")

    assert (unknown.status_code, unknown.json()) == (200, None)
    assert (refused.status_code, refused.json()["error"]) == (503, "secrets_unavailable")


# It never ends: what it sends is the tables a change wrote
_STREAM = "/api/events"
# These take the key of another agent of yours, never a session
_AGENTS = re.compile(rf"/api/agent(/|$)|{MCP_PATH}$")


def _routes(app: FastAPI) -> list[tuple[str, str]]:
    """Each method and address of the app's, signing out the last."""
    found = {
        (method, re.sub(r"\{[^}]*\}", str(uuid7()), route.path))
        for route in iter_route_contexts(app.router.routes)
        if route.path is not None and route.path != _STREAM
        # The MCP server's names none: its clients post
        for method in route.methods or ("POST",)
    }
    return sorted(found, key=lambda each: (each[1] == "/api/sign-out", each))


async def test_no_route_answers_with_the_master_key_or_the_check_code(
    jess: Jess, user_id: UUID, caplog: pytest.LogCaptureFixture, tmp_path: Path
) -> None:
    """Every route of Jess and of `secrets`, called as its caller does, once the kit was written and its code typed."""
    jess.vault.store(user=user_id, details=details(), value="sk-1")
    kit = jess.vault.write_kit("")
    proxy = Proxy(SecretStr("the-proxy-credential"), tmp_path / "no signing key")
    secrets = service(jess.vault, proxy=proxy)

    def credential(path: str) -> dict[str, str]:
        given = proxy.credential.get_secret_value() if path.startswith(PROXY_PATH) else TOKEN
        return {"Authorization": f"Bearer {given}"}

    async with jess.database.transaction(user_id=user_id) as session:
        work = await space(session, "Work")
    agent_key = (await make_key(jess.api, work))["secret"]

    with capture_logs() as events:
        await jess.look()
        assert (await jess.check(_code(kit))).status_code == 200
        async with as_agent(jess.app, agent_key) as agent:
            answers = [
                await (agent if _AGENTS.match(path) else jess.api).request(
                    method, path, headers=write_headers(), json={}
                )
                for method, path in _routes(jess.app)
            ]
        async with AsyncClient(transport=ASGITransport(secrets), base_url="http://secrets") as client:
            answers += [
                await client.request(method, path, headers=credential(path), json={})
                for method, path in _routes(secrets)
            ]

    assert 401 not in {answer.status_code for answer in answers}
    paths = {answer.request.url.path for answer in answers}
    assert {
        "/api/recovery-kit",
        "/api/secrets",
        "/api/agent/items",
        MCP_PATH,
        "/recovery-kit",
        "/forward",
        f"{PROXY_PATH}policy",
    } <= paths
    seen = repr(events) + caplog.text + "".join(answer.text + repr(answer.headers) for answer in answers)
    encoded = [base64.b64encode(jess.key), base64.urlsafe_b64encode(jess.key), jess.key.hex().encode()]
    assert [form for form in encoded if form.decode() in seen] == []
    assert _code(kit) not in seen
