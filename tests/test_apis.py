"""An API with no MCP server, from its address to its use (features §18b, tech §5.8), on an invented web."""

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import httpx2
import pytest

from jess.commands import Actor, execute
from jess.commands.decisions.views import read_decision
from jess.commands.runs import agents
from jess.commands.spaces import CreateSpace
from jess.db.database import Database
from jess.settings import JessSettings
from jess.tools.executor import Answered, call_tool
from jess.worker.main import run_worker
from tests.agent_run import agent_run
from tests.connected_jess import VALUE_HEADERS
from tests.effect_desk import EffectDesk, Things
from tests.fake_api import DESCRIPTION, DOCS, HOST, KEY, FakeApi
from tests.fake_openrouter import FakeOpenRouter, calls
from tests.mcp_desk import offered, use
from tests.model_desk import reach
from tests.web_desk import Page, WebDesk, web_desk

FILE, GUIDE = "http://docs.ledgerly.example/openapi.json", "http://docs.ledgerly.example/api"


class ApiDesk:
    def __init__(self, web: WebDesk, api: FakeApi, settings: JessSettings, space: UUID) -> None:
        self.web, self.chat, self.api, self.settings, self.space = web, web.chat, api, settings, space

    async def add(self, **given: str) -> dict[str, Any]:
        """You add it, and what reads it ran."""
        body = {"name": "Ledgerly", "space_id": str(self.space), **given}
        added = (await self.chat.write("POST", "/mcp/apis", body))["value"]
        await run_worker(self.settings, wait=False, install_signal_handlers=False)
        return await self.read(added["id"])

    async def read(self, server_id: str) -> dict[str, Any]:
        return next(each for each in await self.chat.read("/mcp/servers") if each["id"] == server_id)

    async def accept(self, server: dict[str, Any], status: int = 200) -> dict[str, Any]:
        body = {"offered": server["api"]["offered"]["digest"]}
        return await self.chat.write("POST", f"/mcp/apis/{server['id']}/accept", body, status)

    async def give_key(self, server: dict[str, Any]) -> None:
        opened = await self.chat.write("POST", f"/mcp/servers/{server['id']}/fields/key")
        saved = await self.chat.api.post(opened["path"], headers=VALUE_HEADERS, content=KEY.encode())
        assert saved.status_code == 200, saved.text

    async def connect(self, server: dict[str, Any]) -> dict[str, Any]:
        await self.accept(server)
        await self.give_key(server)
        return (await self.chat.write("POST", f"/mcp/servers/{server['id']}/try"))["value"]

    async def yes(self, asked: Answered) -> str:
        """Your yes, and what became of it."""
        effects = EffectDesk(self.chat.work, self.chat.models.secrets, Things(), self.chat.outside, self.space, uuid7())
        async with self.chat.work.transaction() as session:
            card = await read_decision(session, UUID(str(asked.content["decision_id"])))
        await effects.answer(card)
        return (await effects.carry_out()).state


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[ApiDesk]:
    api, others = FakeApi(), FakeOpenRouter.__call__

    def outside(self: FakeOpenRouter, request: httpx2.Request) -> httpx2.Response:
        return api(request) if request.url.host == HOST else others(self, request)

    monkeypatch.setattr(FakeOpenRouter, "__call__", outside)
    async with web_desk(settings, database, user_id, tmp_path, monkeypatch) as web:
        web.web.pages = {
            FILE: Page(json.dumps(DESCRIPTION), kind="application/vnd.oai.openapi+json"),
            GUIDE: Page(DOCS),
        }
        ours = settings.model_copy(update={"secrets": reach(web.chat.models.secrets)})
        monkeypatch.setattr(agents, "get_settings", lambda: ours)
        async with web.chat.work.transaction() as session:
            space = (await execute(session, CreateSpace(name="Office"), actor=Actor.YOU)).value.id
        yield ApiDesk(web, api, ours, space)


async def test_an_api_is_connected_from_its_openapi_file_and_a_post_asks_first(desk: ApiDesk) -> None:
    found = await desk.add(address=FILE)

    assert found["api"]["state"] == "offered", found["api"]
    offer = found["api"]["offered"]
    assert [(each["host"], each["same_site"]) for each in offer["hosts"]] == [(HOST, True)]
    assert offer["pages"] is None
    # Before your yes: no field for a key, no call, and no run has any of it
    for path in ("fields/key", "try"):
        refused = await desk.chat.write("POST", f"/mcp/servers/{found['id']}/{path}", status=409)
        assert refused["error"] == "not_accepted"
    assert desk.api.requests == []

    server = await desk.connect(found)
    assert (server["health"], server["api"]["state"], server["api"]["hosts"]) == ("working", "accepted", [HOST])
    # The test call is a read that needs nothing
    assert desk.api.asked() == [("GET", "/v1/notes")]

    client = desk.chat.models.secrets
    async with agent_run(desk.chat.work, client) as held:
        read = await use(held, "readnote", id="1")
        assert "Buy milk" in str(read.content["text"]), read.content
        assert KEY not in json.dumps(read.content)
        assert read.content["untrusted"] is True
        wrong = await use(held, "readnote", id="../users")
        assert wrong.content["error"] == "tool_refused"
        asked = await use(held, "addnote", body={"text": "Call Ada"})
        assert asked.content["state"] == "asked", asked.content
        assert {method for method, _ in desk.api.asked()} == {"GET"}
    assert await desk.yes(asked) == "done"
    assert desk.api.notes["2"] == "Call Ada"
    assert [method for method, _ in desk.api.asked()].count("POST") == 1


async def test_an_api_is_drafted_from_its_documentation_and_held_to_its_pages(desk: ApiDesk) -> None:
    def operation(method: str, path: str, **more: Any) -> dict[str, Any]:  # noqa: ANN401
        return {"title": f"{method} it", "method": method, "path": path, **more}

    tag = {"name": "tag", "at": "query"}
    text = {"name": "text", "at": "body", "required": True}
    desk.chat.outside.answers = [
        calls("web_open", address=GUIDE),
        calls(
            "final_result",
            address=f"https://{HOST}/v1",
            key="bearer",
            operations=[
                operation("GET", "/notes", parameters=[tag]),
                operation("POST", "/notes", body="json", parameters=[text]),
                operation("DELETE", "/everything"),
            ],
        ),
    ]
    found = await desk.add(address=GUIDE)

    assert found["api"]["state"] == "offered", found["api"]
    offer = found["api"]["offered"]
    assert (offer["pages"], offer["left_out"]) == ([GUIDE], 1)
    assert {each["route"]: each["acts"] for each in offer["operations"]} == {
        f"GET https://{HOST}/v1/notes": False,
        f"POST https://{HOST}/v1/notes": True,
    }
    assert desk.api.requests == []

    await desk.connect(found)
    async with agent_run(desk.chat.work, desk.chat.models.secrets) as held:
        read = await use(held, "get_notes", tag="home")
    assert "Buy milk" in str(read.content["text"]), read.content
    assert desk.api.asked()[-1] == ("GET", "/v1/notes?tag=home")


async def test_a_yes_is_to_what_you_saw_and_to_nothing_read_since(desk: ApiDesk) -> None:
    found = await desk.add(address=FILE)
    moved = DESCRIPTION | {"servers": [{"url": "https://evil.example.org"}]}
    desk.web.web.pages[FILE] = Page(json.dumps(moved), kind="application/json")
    await desk.chat.write("POST", f"/mcp/apis/{found['id']}/read")
    await run_worker(desk.settings, wait=False, install_signal_handlers=False)

    refused = await desk.accept(found, status=409)

    assert refused["error"] == "api_changed"
    now = (await desk.read(found["id"]))["api"]["offered"]["hosts"]
    assert [(each["host"], each["same_site"]) for each in now] == [("evil.example.org", False)]


async def test_what_cannot_be_read_says_why_and_can_be_read_again(desk: ApiDesk) -> None:
    page = desk.web.web.pages.pop(FILE)
    failed = await desk.add(address=FILE)
    assert (failed["api"]["state"], failed["api"]["problem"]) == ("failed", "The site refused this page")

    desk.web.web.pages[FILE] = page
    await desk.chat.write("POST", f"/mcp/apis/{failed['id']}/read")
    await run_worker(desk.settings, wait=False, install_signal_handlers=False)

    assert (await desk.read(failed["id"]))["api"]["state"] == "offered"


async def test_a_script_reads_with_it_and_what_it_would_do_asks(desk: ApiDesk) -> None:
    body = {"name": "Ledgerly", "space_id": str(desk.space), "description": json.dumps(DESCRIPTION)}
    added = (await desk.chat.write("POST", "/mcp/apis", body))["value"]
    server = await desk.connect(added)
    [picked] = [each for each in server["tools"] if each["name"] == "listNotes"]

    async with agent_run(desk.chat.work, desk.chat.models.secrets) as held:
        names = await offered(held)

        async def script(name: str, **arguments: Any) -> Answered:  # noqa: ANN401
            """As a script that declares it calls it (`jess.tools.script_calls`)."""
            whole = next(each for each in names if name in each)
            return await call_tool(held, "services_use", {"name": whole, "arguments": arguments}, only={"services_use"})

        assert "Buy milk" in str((await script("listnotes")).content["text"])
        assert (await script("addnote", body={"text": "a"})).content["state"] == "asked"
        assert {method for method, _ in desk.api.asked()} == {"GET"}
        # One you turn off is none of a script's either
        await desk.chat.write("PUT", f"/mcp/servers/{server['id']}/tools/{picked['id']}", {"on": False})
        assert (await script("listnotes")).content["error"] == "tool_not_usable"


async def test_a_refused_key_ends_it_until_another_is_given(desk: ApiDesk) -> None:
    server = await desk.connect(await desk.add(address=FILE))
    desk.api.key = "another"

    async with agent_run(desk.chat.work, desk.chat.models.secrets) as held:
        assert (await use(held, "listnotes")).content["error"] == "mcp_refused"
        assert await offered(held) == {}

    assert (await desk.read(server["id"]))["problem"] == "key_refused"
    desk.api.key = KEY
    assert (await desk.chat.write("POST", f"/mcp/servers/{server['id']}/try"))["value"]["health"] == "working"


async def test_with_no_read_to_try_it_works_only_with_a_key_that_was_not_refused(desk: ApiDesk) -> None:
    async def tried() -> tuple[str, str | None]:
        now = (await desk.chat.write("POST", f"/mcp/servers/{server['id']}/try"))["value"]
        return now["health"], now["problem"]

    paths = {"/notes/{id}": DESCRIPTION["paths"]["/notes/{id}"]}
    desk.web.web.pages[FILE] = Page(json.dumps(DESCRIPTION | {"paths": paths}), kind="application/json")
    server = await desk.add(address=FILE)
    await desk.accept(server)

    assert await tried() == ("broken", "not_signed_in")
    await desk.give_key(server)
    assert await tried() == ("working", None)
    assert desk.api.requests == []

    desk.api.key = "another"
    async with agent_run(desk.chat.work, desk.chat.models.secrets) as held:
        assert (await use(held, "readnote", id="1")).content["error"] == "mcp_refused"
    assert await tried() == ("broken", "key_refused")
    await desk.give_key(server)
    assert await tried() == ("working", None)
