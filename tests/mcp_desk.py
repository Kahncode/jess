"""Jess with a fake MCP server on the web: what you do in Settings, and what a run does with its tools."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid7

from httpx2 import Response
from pydantic_ai import RunContext
from pydantic_ai.models.test import TestModel
from pydantic_ai.usage import RunUsage
from sqlalchemy import text

from jess.agents.toolset import RunTools
from jess.commands.runs.leases import HeldRun
from jess.db.database import Database
from jess.jobs import Work
from jess.settings import JessSettings
from jess.tools.executor import Answered, call_tool
from shared.mcp_contract import MCP_REDIRECT_PATH
from tests.conftest import write_headers
from tests.connected_jess import VALUE_HEADERS, ConnectedJess, connected_jess
from tests.effect_desk import EffectDesk, Things, verdict
from tests.egress_stand_in import StandInEgress
from tests.fake_mcp import ADDRESS, APP, KEY, FakeMcp
from tests.fake_openrouter import FakeOpenRouter
from tests.outside_desk import NOW


class McpDesk:
    def __init__(self, jess: ConnectedJess, work: Work, server: FakeMcp, model: FakeOpenRouter) -> None:
        self.jess, self.work, self.server = jess, work, server
        self.effects = EffectDesk(work, jess.secrets, Things(), model, jess.space, uuid7())

    async def ask(self, method: str, path: str, body: Any = None) -> Response:  # noqa: ANN401
        return await self.jess.api.request(method, f"/api/mcp{path}", headers=write_headers(), json=body)

    async def add(self, way: str, name: str = "Notes", space: UUID | None = None, address: str = ADDRESS) -> str:
        body = {"name": name, "address": address, "space_id": str(space or self.jess.space), "way": way}
        added = await self.ask("POST", "/servers", body)
        assert added.status_code == 200, added.text
        return added.json()["value"]["id"]

    async def connect(self, way: str = "open", name: str = "Notes", space: UUID | None = None) -> dict[str, Any]:
        """To its end, as the server lets in: its tools are listed."""
        self.server.lets = {"open": "anyone", "key": "key"}.get(way, "sign_in")
        server_id = await self.add(way, name, space)
        if way in {"key", "app"}:
            await self.type_in(server_id, way, KEY if way == "key" else json.dumps(APP))
        if way in {"registration", "app"}:
            assert await self.sign_in(server_id) == {"server": server_id}
            return await self.read(server_id)
        return await self.test(server_id)

    async def type_in(self, server_id: str, what: str, value: str) -> None:
        opened = await self.ask("POST", f"/servers/{server_id}/fields/{what}")
        assert opened.status_code == 200, opened.text
        saved = await self.jess.api.post(opened.json()["path"], headers=VALUE_HEADERS, content=value.encode())
        assert saved.status_code == 200, saved.text

    async def sign_in(self, server_id: str) -> dict[str, str]:
        """What the page is told, once you allowed it at the service."""
        started = await self.ask("POST", f"/servers/{server_id}/sign-in")
        assert started.status_code == 200, started.text
        back = await self.jess.returning.get(MCP_REDIRECT_PATH, params=self.server.consent(started.json()["address"]))
        assert back.status_code == 303, back.text
        return {name: value for name, (value,) in parse_qs(urlsplit(back.headers["location"]).query).items()}

    async def test(self, server_id: str) -> dict[str, Any]:
        tried = await self.ask("POST", f"/servers/{server_id}/try")
        assert tried.status_code == 200, tried.text
        return tried.json()["value"]

    async def read(self, server_id: str) -> dict[str, Any]:
        servers = (await self.jess.api.get("/api/mcp/servers")).json()
        return next(each for each in servers if each["id"] == server_id)

    async def cards(self) -> list[dict[str, Any]]:
        return [each for each in await self.jess.cards() if each["kind"].startswith("mcp.")]

    async def everything_kept(self) -> str:
        return await everything_kept(self.work)


async def everything_kept(work: Work) -> str:
    """Every row of Jess's database."""
    async with work.transaction() as session:
        readable = "SELECT table_name FROM information_schema.role_table_grants WHERE table_schema = 'public'"
        readable += " AND privilege_type = 'SELECT' AND grantee = current_user"
        names = (await session.execute(text(readable))).scalars().all()
        assert "tool_calls" in names
        tables = [text(f"SELECT t::text FROM {each} t") for each in names]  # noqa: S608 - our own
        rows = [(await session.execute(each)).scalars().all() for each in tables]
    return "\n".join(row for each in rows for row in each)


async def offered(held: HeldRun) -> dict[str, str]:
    """What the model is told of, by name: only those of the services."""
    ctx = RunContext(deps=None, model=TestModel(), usage=RunUsage())
    tools = await RunTools(held, lambda: NOW).get_tools(ctx)
    told = {name: str(each.tool_def.description) for name, each in tools.items()}
    return {
        name: each for name, each in told.items() if name == "services_find" or "a service the user connected" in each
    }


async def use(held: HeldRun, tool: str, **arguments: Any) -> Answered:  # noqa: ANN401
    """Call the one offered whose name holds `tool`."""
    name = next(each for each in await offered(held) if tool in each)
    return await call_tool(held, name, arguments)


@asynccontextmanager
async def mcp_desk(
    settings: JessSettings, database: Database, user_id: UUID, folder: Path, egress: StandInEgress | None = None
) -> AsyncIterator[McpDesk]:
    server, model = FakeMcp(), FakeOpenRouter()
    model.answer = verdict()
    async with connected_jess(settings, database, user_id, folder, model, server=server, egress=egress) as jess:
        yield McpDesk(jess, Work(database, user_id), server, model)
