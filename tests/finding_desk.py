"""Asking to connect a service, on an invented web: its pages, its server, and how old its domain is."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
import pytest

from jess.commands import Actor, execute
from jess.commands.runs import agents
from jess.commands.spaces import CreateSpace
from jess.db.database import Database
from jess.settings import JessSettings
from jess.worker.main import run_worker
from tests.connected_jess import VALUE_HEADERS
from tests.fake_domains import FakeDomains
from tests.fake_mcp import ADDRESS, HOST, KEY, SIGN_IN_HOST, FakeMcp
from tests.fake_openrouter import FakeOpenRouter, Reply, calls
from tests.model_desk import reach
from tests.web_desk import Page, WebDesk, web_desk

# On the domain of the server, and on another
GUIDE, ELSEWHERE = "http://docs.example.com/connect", "http://ledgerly.example/connect"
SAYS = f"<title>Connect an assistant</title><p>Add the server <code>{ADDRESS}</code> with your key.</p>"


def drafted(**given: Any) -> dict[str, Any]:  # noqa: ANN401
    """What the researcher writes of one."""
    said = {"name": "Ledgerly", "why": "It is what you asked for", "kind": "server", "page": GUIDE}
    return said | {"site": "example.com", "address": ADDRESS} | given


def writes(*options: dict[str, Any]) -> Reply:
    return calls("final_result", options=list(options))


@dataclass
class FindingDesk:
    web: WebDesk
    server: FakeMcp
    domains: FakeDomains
    settings: JessSettings
    space: UUID

    async def look(self, asked: str, *steps: Reply | Callable[[str], Reply]) -> dict[str, Any]:
        """You ask in Settings, and what looks for it ran."""
        self.web.chat.outside.answers = [*steps]
        looking = await self.web.chat.write("POST", "/mcp/found", {"asked": asked})
        assert looking["state"] == "looking"
        await run_worker(self.settings, wait=False, install_signal_handlers=False)
        return await self.web.chat.read(f"/mcp/found/{looking['id']}")

    async def yes(self, found: dict[str, Any], status: int = 200) -> dict[str, Any]:
        body = {"space_id": str(self.space)}
        answer = await self.web.chat.write("POST", f"/mcp/found/{found['id']}/connect", body, status)
        return answer["value"] if status == 200 else answer

    async def finish(self, server: dict[str, Any]) -> dict[str, Any]:
        """You type its key in, and test it."""
        opened = await self.web.chat.write("POST", f"/mcp/servers/{server['id']}/fields/key")
        saved = await self.web.chat.api.post(opened["path"], headers=VALUE_HEADERS, content=KEY.encode())
        assert saved.status_code == 200, saved.text
        return (await self.web.chat.write("POST", f"/mcp/servers/{server['id']}/try"))["value"]


@asynccontextmanager
async def finding_desk(
    settings: JessSettings, database: Database, user: UUID, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[FindingDesk]:
    server, domains, others = FakeMcp(lets="key"), FakeDomains(registered={}), FakeOpenRouter.__call__

    def outside(self: FakeOpenRouter, request: httpx2.Request) -> httpx2.Response:
        if domains.answers_for(request):
            return domains(request)
        return server(request) if request.url.host in {HOST, SIGN_IN_HOST} else others(self, request)

    monkeypatch.setattr(FakeOpenRouter, "__call__", outside)
    async with web_desk(settings, database, user, folder, monkeypatch) as web:
        web.web.pages = {GUIDE: Page(SAYS), ELSEWHERE: Page(SAYS)}
        web.web.results = [(GUIDE, "Connect an assistant", "How"), (ELSEWHERE, "Ledgerly", "How")]
        ours = settings.model_copy(update={"secrets": reach(web.chat.models.secrets)})
        monkeypatch.setattr(agents, "get_settings", lambda: ours)
        async with web.chat.work.transaction() as session:
            space = (await execute(session, CreateSpace(name="Office"), actor=Actor.YOU)).value.id
        yield FindingDesk(web, server, domains, ours, space)
