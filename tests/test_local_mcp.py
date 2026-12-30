"""MCP servers made for one's own computer, run in the sandbox (tech §5.2): connecting one, and what it can't do."""

import json
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.decisions.views import read_decision
from jess.commands.mcp.local import kept, process
from jess.commands.mcp.local.folders import folder_of
from jess.commands.runs.leases import HeldRun
from jess.db.database import Database
from jess.settings import JessSettings
from jess.tools.executor import call_tool
from tests.local_mcp_desk import API, KEY, LEDGER, OTHER, LocalDesk, local_desk
from tests.local_servers import PYTHON
from tests.mcp_desk import offered, use

WEATHER = {"command": "npx", "args": ["-y", "weather@^1.0.0", "--metric"], "env": {"WEATHER_TOKEN": KEY}}


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[LocalDesk]:
    async with local_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


async def said(held: HeldRun, tool: str, words: str = "", of: str = "") -> Any:  # noqa: ANN401
    """What its tool answered, out of the marks of someone else's words. `of`: the service, when there are several."""
    name = next(name for name, told in (await offered(held)).items() if tool in name and of in told)
    answered = await call_tool(held, name, {"words": words})
    assert answered.status == "done", answered.content
    text = re.sub(r"<<(end )?outside \w+>>", "", answered.content["text"])
    return json.loads(text) if text.startswith("{") else text


async def test_a_python_server_is_connected_from_a_configuration_and_its_key_goes_to_its_host_alone(
    desk: LocalDesk, capfd: pytest.CaptureFixture[str]
) -> None:
    server = await desk.connect()

    assert server["address"] is None
    local = server["local"]
    assert (local["package"], local["version"], local["hosts"]) == ("ledger", "1.0", [API])
    assert (local["variables"], [each["name"] for each in local["keys"]]) == (["LEDGER_URL"], ["LEDGER_KEY"])
    assert {each["name"]: each["acts"] for each in server["tools"]}["send"] is True
    async with desk.mcp.effects.run() as held:
        looked = await said(held, "look")
        assert await said(held, "ask", f"http://{API}/v1") == "served"
        # The same process answers, until the run ends
        assert (await said(held, "keep", "one"), await said(held, "keep", "two")) == ("", "one")
    given = looked["environment"]
    assert looked["arguments"] == ["--quiet"]
    assert given["LEDGER_KEY"].startswith("jess-placeholder-")
    assert [each.headers["authorization"] for each in desk.sent_to(API)] == [f"Bearer {KEY}"]
    out = capfd.readouterr()
    everything = f"{await desk.mcp.everything_kept()} {server} {looked} {out.out} {out.err}"
    assert "LEDGER_KEY" in everything
    assert KEY not in everything

    # What it wrote in its folder is there in the next run
    async with desk.mcp.effects.run() as held:
        assert await said(held, "keep") == "onetwo"


async def test_a_node_server_is_connected_with_what_it_needs_and_answers(desk: LocalDesk) -> None:
    [added] = (await desk.paste(Weather=WEATHER))["servers"]
    await desk.ask("PUT", f"/servers/{added['id']}/hosts", {"hosts": [API]})
    await desk.accept(added["id"])
    assert (await desk.mcp.test(added["id"]))["local"]["version"] == "1.4.0"
    async with desk.mcp.effects.run() as held:
        answered = await said(held, "ask", f"http://{API}/today")
    assert answered.startswith("served --metric jess-placeholder-")
    assert [each.headers["x-api-key"] for each in desk.sent_to(API)] == [KEY]


async def test_a_server_finds_its_own_folder_and_nothing_of_another_nor_of_jess(desk: LocalDesk) -> None:
    """What it is given: that nothing else is within its reach is the sandbox's own (`tests/sandbox`)."""
    ledger = await desk.connect()
    await desk.connect("Diary", LEDGER | {"env": {"OTHER": "yes"}})
    async with desk.mcp.effects.run() as held:
        await said(held, "keep", "of the ledger", of="Ledger")
    async with desk.mcp.effects.run() as held:
        looked = await said(held, "look", of="Diary")
    assert looked["files"] == []
    assert looked["beside"] == ["home", "packages", "start.json"]
    assert [each for each in looked["packages"] if "dist-info" not in each] == ["ledger.py"]
    given = looked["environment"]
    assert (given["OTHER"], "LEDGER_KEY" in given) == ("yes", False)
    assert not [name for name in given if name.startswith(("JESS", "GIT_", "DATABASE", "CONFIG"))]

    kept = folder_of(UUID(ledger["id"]))
    assert kept.read().files == {"notes.txt": b"of the ledger"}
    assert (await desk.mcp.ask("DELETE", f"/servers/{ledger['id']}")).status_code == 200
    assert kept.read().files == {}


async def test_a_host_that_was_not_accepted_is_refused_and_offered_once(desk: LocalDesk) -> None:
    server = await desk.connect()
    for _ in range(2):
        async with desk.mcp.effects.run() as held:
            assert "refused 403" in await said(held, "ask", f"http://{OTHER}/v1")
    assert desk.sent_to(OTHER) == []
    [card] = [each for each in await desk.mcp.cards() if each["kind"] == "mcp.host"]
    assert {each["label"]: each["value"] for each in card["payload"]["facts"]}["Site"] == OTHER

    body = {"version": card["version"], "answer": {"template": "approve", "approved": True}}
    done = await desk.mcp.jess.write(f"/api/decisions/{card['id']}/answer", body)
    assert done.status_code == 200, done.text
    assert (await desk.mcp.read(server["id"]))["local"]["hosts"] == [API, OTHER]
    async with desk.mcp.effects.run() as held:
        assert await said(held, "ask", f"http://{OTHER}/v1") == "served"
    assert [each.headers["authorization"] for each in desk.sent_to(OTHER)] == [f"Bearer {KEY}"]


async def test_an_action_of_it_waits_for_a_yes_and_is_then_done_once(desk: LocalDesk) -> None:
    server = await desk.connect()
    async with desk.mcp.effects.run() as held:
        assert (await use(held, "send", words="Hello")).content["state"] == "asked"
    kept = folder_of(UUID(server["id"]))
    assert kept.read().files == {}
    [card] = await desk.mcp.jess.cards()
    async with desk.mcp.work.transaction() as session:
        view = await read_decision(session, UUID(card["id"]))
    await desk.mcp.effects.answer(view)
    assert (await desk.mcp.effects.carry_out()).state == "done"
    assert kept.read().files == {"sent.txt": b"Hello"}


@pytest.mark.parametrize(
    ("package", "why"),
    [
        ({"days_ago": 2}, "package_refused"),
        ({"hole": True}, "package_vulnerable"),
    ],
)
async def test_a_package_of_node_is_held_to_the_rules_of_python_s(
    desk: LocalDesk, package: dict[str, Any], why: str
) -> None:
    """What it needs, too: here `units`, of which `weather` takes this one version."""
    if package.pop("hole", False):
        desk.indexes.node.holes["units"] = {
            "id": 1,
            "url": "https://example.org/GHSA-invented",
            "title": "Invented",
            "severity": "high",
            "vulnerable_versions": "<3",
        }
    desk.indexes.node.publish("units", "2.1.0", **package)
    [added] = (await desk.paste(Weather=WEATHER))["servers"]
    refused = await desk.mcp.ask("POST", f"/servers/{added['id']}/version")
    assert (refused.status_code, refused.json()["error"]) == (422, why), refused.text


async def test_a_new_version_is_not_used_before_a_yes(desk: LocalDesk) -> None:
    [added] = (await desk.paste(Ledger=LEDGER))["servers"]
    refused = await desk.mcp.ask("POST", f"/servers/{added['id']}/try")
    assert (refused.status_code, refused.json()["error"]) == (409, "not_accepted")
    await desk.accept(added["id"])
    await desk.mcp.test(added["id"])

    desk.indexes.python.publish("ledger", "2.0", code=PYTHON, programs="ledger = ledger:main")
    found = await desk.ask("POST", f"/servers/{added['id']}/version")
    assert (found["local"]["version"], found["local"]["offered"]["version"]) == ("1.0", "2.0")
    async with desk.mcp.effects.run() as held:
        assert "ledger-1.0.dist-info" in (await said(held, "look"))["packages"]
    wrong = await desk.mcp.ask("POST", f"/servers/{added['id']}/version/accept", {"offered": "another"})
    assert wrong.json()["error"] == "version_changed"
    await desk.accept(added["id"])
    async with desk.mcp.effects.run() as held:
        assert "ledger-2.0.dist-info" in (await said(held, "look"))["packages"]


@pytest.mark.parametrize(("tool", "code"), [("hang", "server_silent"), ("crash", "server_stopped")])
async def test_a_server_that_hangs_or_crashes_ends_its_call_alone(
    desk: LocalDesk, monkeypatch: pytest.MonkeyPatch, tool: str, code: str
) -> None:
    await desk.connect()
    monkeypatch.setattr(process, "USE_SECONDS", 0.5)
    monkeypatch.setattr(process, "_ENDS_WITHIN_SECONDS", 0.5)
    async with desk.mcp.effects.run() as held:
        failed = await use(held, tool, words="")
        assert (failed.status, failed.content["error"]) == ("refused", code)
        # The run goes on, and so may the server, started again
        assert await said(held, "keep", "still here") == ""


async def test_its_process_ends_with_the_run(desk: LocalDesk) -> None:
    await desk.connect()
    async with desk.mcp.effects.run() as held:
        await said(held, "keep", "one")
        [process] = kept._TASKS  # noqa: SLF001 - what a run leaves behind
        assert not process.done()
    assert process.done()
