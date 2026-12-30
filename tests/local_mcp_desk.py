"""Jess with the MCP servers you run in the sandbox: what you paste, the package indexes, and the services they reach."""

import json
import os
import shutil
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.library import installing, published
from jess.commands.mcp.local import npm, runs
from jess.db.database import Database
from jess.jobs import Work
from jess.library import checks
from jess.settings import JessSettings
from jess_sandbox import asked, confine
from tests import fake_index, fake_npm
from tests.code_desk import code_desk
from tests.connected_jess import VALUE_HEADERS
from tests.egress_stand_in import Asked, StandInEgress, stand_in_egress
from tests.local_servers import NODE, PYTHON
from tests.mcp_desk import McpDesk, mcp_desk

KEY = "invented-key-8c1e44"
API, OTHER = "api.example.com", "other.example.org"
LEDGER = {
    "command": "uvx",
    "args": ["ledger", "--quiet"],
    "env": {"LEDGER_URL": f"https://{API}/v1", "LEDGER_KEY": KEY},
}


class Indexes:
    """What is beyond the sandbox: two package indexes, and services that answer everyone alike."""

    def __init__(self) -> None:
        self.python, self.node = fake_index.FakeIndex(), fake_npm.FakeNpm()
        self.python.publish("ledger", "1.0", code=PYTHON, programs="ledger = ledger:main")
        self.node.publish("units", "2.1.0")
        self.node.publish("weather", "1.4.0", NODE, needs={"units": "^2.0.0"})

    def outside(self, sent: Asked) -> tuple[int, str, bytes]:
        if sent.host == fake_index.HOST:
            found = self.python.answer(sent.path)
            return (200, *found) if found else (404, "text/plain", b"")
        if sent.host == fake_npm.HOST:
            return self.node.answer(sent.path)
        return 200, "text/plain", b"served"


class LocalDesk:
    def __init__(self, mcp: McpDesk, egress: StandInEgress, indexes: Indexes, root: Path) -> None:
        self.mcp, self.egress, self.indexes, self.root = mcp, egress, indexes, root

    async def paste(self, **servers: Any) -> dict[str, Any]:  # noqa: ANN401
        path, text = f"/api/mcp/configurations?space_id={self.mcp.jess.space}", json.dumps({"mcpServers": servers})
        answer = await self.mcp.jess.api.post(path, headers=VALUE_HEADERS, content=text.encode())
        assert answer.status_code == 200, answer.text
        return answer.json()

    async def ask(self, method: str, path: str, body: Any = None) -> dict[str, Any]:  # noqa: ANN401
        answer = await self.mcp.ask(method, path, body)
        assert answer.status_code == 200, answer.text
        return answer.json()["value"]

    async def accept(self, server_id: str) -> dict[str, Any]:
        """The version that is found, whichever it is."""
        found = await self.ask("POST", f"/servers/{server_id}/version")
        yes = {"offered": found["local"]["offered"]["digest"]}
        return await self.ask("POST", f"/servers/{server_id}/version/accept", yes)

    async def connect(self, name: str = "Ledger", server: dict[str, Any] | None = None) -> dict[str, Any]:
        """To its end: its tools are listed."""
        [added] = (await self.paste(**{name: server or LEDGER}))["servers"]
        await self.accept(added["id"])
        connected = await self.mcp.test(added["id"])
        assert (connected["health"], connected["problem"]) == ("working", None)
        return connected

    def sent_to(self, host: str) -> list[Asked]:
        return [each for each in self.egress.let_out if each.host == host]


@asynccontextmanager
async def local_desk(
    settings: JessSettings, database: Database, user_id: UUID, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[LocalDesk]:
    """The tests' Python, uv and Node, the invented indexes, and room for processes: all those of this user count."""
    monkeypatch.setattr(checks, "PYTHON", sys.executable)
    found = [shutil.which(name) for name in ("uv", "npm", "node")]
    assert all(found), "uv, npm and node must be on the PATH"
    path = os.pathsep.join((confine.ENVIRONMENT["PATH"], *(str(Path(each).parent) for each in found if each)))
    monkeypatch.setitem(confine.ENVIRONMENT, "PATH", path)
    monkeypatch.setattr(asked, "MOST", replace(asked.MOST, processes=5000))
    for module in (installing, runs):
        monkeypatch.setattr(module, "LIMITS", replace(module.LIMITS, processes=5000))
    for module, index in ((published, fake_index), (npm, fake_npm)):
        monkeypatch.setattr(module, "INDEX", index.ADDRESS)
        monkeypatch.setattr(module, "HOSTS", (index.HOST,))
    here = folder / "un dossier é"
    here.mkdir()
    indexes = Indexes()
    with stand_in_egress(here, indexes.outside) as egress:
        async with mcp_desk(settings, database, user_id, here, egress) as mcp:
            around = {"proxy": ("127.0.0.1", egress.port)}
            work = Work(database, user_id)
            async with code_desk(settings, work, mcp.jess.secrets, here, monkeypatch, **around) as code:
                yield LocalDesk(mcp, egress, indexes, code.root)
