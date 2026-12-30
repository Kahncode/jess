"""The `secrets` service with a fake MCP server beyond it, and what `jess` asks of it, over HTTP."""

import base64
import json
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import httpx2

from jess_secrets.crypto import new_key
from jess_secrets.vault import Vault
from shared.mcp_contract import mcp_connection
from shared.secrets_contract import VALUE_MEDIA_TYPE
from shared.tool_use import ToolUse, tool_action
from tests.fake_mcp import ADDRESS, APP, HOST, KEY, FakeMcp
from tests.secrets_service import TOKEN, details, service

USER, SPACE = UUID(int=1), UUID(int=2)


class McpBench:
    def __init__(self, vault: Vault, server: FakeMcp) -> None:
        self.vault, self.server = vault, server
        self.connection = mcp_connection(uuid7())
        self.account = {"user": str(USER), "connection": self.connection, "label": "Notes"}
        headers = {"Authorization": f"Bearer {TOKEN}"}
        transport = httpx2.ASGITransport(service(vault, server))
        self.http = httpx2.AsyncClient(transport=transport, base_url="http://secrets:8082", headers=headers)

    async def keep(self, way: str, **given: Any) -> httpx2.Response:  # noqa: ANN401
        record = {"user": str(USER), "connection": self.connection, "address": ADDRESS, "way": way}
        tools = {"reads": ["find_notes"], "actions": ["add_note"]}
        return await self.http.put("/mcp/servers", json=record | tools | given)

    async def connect(self, way: str) -> None:
        """In this way, to its end."""
        assert (await self.keep(way)).status_code == 204
        if way == "key":
            key = details(self.connection, allowed_hosts=[HOST], standalone=False).model_dump(mode="json")
            await self.type_in("/fields", {"user": str(USER), "secret": key}, KEY)
            return
        if way == "app":
            await self.type_in("/mcp/apps/fields", {"account": self.account}, json.dumps(APP))
        done = await self.finish(self.server.consent(await self.start()))
        assert done.status_code == 200, done.text

    async def type_in(self, path: str, body: dict[str, Any], value: str) -> None:
        opened = await self.http.post(path, json=body)
        assert opened.status_code == 201, opened.text
        headers = {"Content-Type": VALUE_MEDIA_TYPE}
        saved = await self.http.post(f"/fields/{opened.json()['token']}", content=value.encode(), headers=headers)
        assert saved.status_code == 200, saved.text

    async def start(self) -> str:
        started = await self.http.post("/mcp/sign-ins", json={"account": self.account})
        assert started.status_code == 201, started.text
        return started.json()["address"]

    async def finish(self, brought: dict[str, str]) -> httpx2.Response:
        return await self.http.post("/mcp/sign-ins/finish", json=brought)

    async def call(self, name: str, arguments: dict[str, Any], **given: Any) -> httpx2.Response:  # noqa: ANN401
        params = {"name": name, "arguments": arguments}
        return await self.send({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params}, **given)

    async def send(self, message: Any, **given: Any) -> httpx2.Response:  # noqa: ANN401
        body = json.dumps(message).encode()
        request = {
            "user": str(USER),
            "connection": self.connection,
            "method": "POST",
            "url": ADDRESS,
            "body": base64.b64encode(body).decode(),
        }
        return await self.http.post("/mcp/stream", json=request | given)

    async def grant(self, claim: dict[str, Any]) -> dict[str, Any]:
        """Your yes to it: the claim, naming its grant."""
        grant_id = str(uuid7())
        same = {name: claim[name] for name in ("action", "target", "version", "digest", "tool")}
        grant = {"id": grant_id, "user": str(USER), "connection": self.connection, "expires_at": "2999-01-01T00:00:00Z"}
        assert (await self.http.post("/grants", json=grant | same)).status_code == 204
        return claim | {"grant": grant_id}


def claim(name: str, arguments: dict[str, Any], **change: Any) -> dict[str, Any]:  # noqa: ANN401
    return {
        "action": tool_action(name),
        "space": str(SPACE),
        "target": name,
        "version": "1",
        "digest": "0" * 64,
        "tool": ToolUse.of(name, arguments).model_dump(),
        "recipients": [],
        "reaches_others": True,
        "undoable": False,
        "tainted": False,
        "answers_you": True,
    } | change


def open_vault(folder: Path) -> Vault:
    return Vault.open(folder / "vault.db", new_key())
