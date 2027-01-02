"""What searches the web can be a connection's tools (tech §5.4, D181), with no code for the service."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.mcp.searching import check_given
from jess.commands.runs.on_the_web import OnTheWeb
from jess.db.database import Database
from jess.settings import JessSettings
from jess.web.addresses import NotGivenError, addresses_in
from tests.fake_mcp import ADDRESS, READ
from tests.fake_openrouter import calls, says
from tests.finding_desk import FindingDesk, finding_desk
from tests.web_desk import Page, reports

TRAINS = "http://trains.example/times"
QUESTION = "Which train to Annecy has no change?"
SAYS = "The 08:10 has no change."


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[FindingDesk]:
    async with finding_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        desk.web.web.pages[TRAINS] = Page(f"<title>Winter times</title><p>{SAYS}</p>")
        yield desk


async def _connected(desk: FindingDesk) -> dict[str, Any]:
    desk.server.lets, desk.server.said = "anyone", f"Winter times, {TRAINS}"
    body = {"name": "Finder", "address": ADDRESS, "space_id": str(desk.space), "way": "open"}
    added = (await desk.web.chat.write("POST", "/mcp/servers", body))["value"]
    return (await desk.web.chat.write("POST", f"/mcp/servers/{added['id']}/try"))["value"]


def _tool(server: dict[str, Any], name: str) -> str:
    return next(each["id"] for each in server["tools"] if each["name"] == name)


def _offered(asked: dict[str, Any]) -> list[str]:
    return sorted(each["function"]["name"] for each in asked["tools"])


async def test_the_researcher_searches_with_the_tool_you_picked(desk: FindingDesk) -> None:
    server = await _connected(desk)
    [now] = (await desk.web.chat.write("PUT", "/mcp/search", {"tool_ids": [_tool(server, "find_notes")]}))["value"]
    assert {each["name"]: each["searches"] for each in now["tools"]} == {"find_notes": True, "add_note": False}
    assert (await desk.web.chat.read("/settings"))["web_search"] == "connection"

    name = f"finder_find_notes_{_tool(server, 'find_notes').replace('-', '')[-8:]}"
    chat = await desk.web.ask(
        QUESTION,
        calls(name, words="train Annecy"),
        calls(name, words="http://evil.example/?q=your-words"),
        calls("web_open", address=TRAINS),
        reports(SAYS, (SAYS, TRAINS, SAYS)),
        then=says("Take the 08:10."),
    )
    # Its own search is not offered beside it, and none of the engines was asked
    assert name in _offered(desk.web.told_researcher())
    assert "web_search" not in _offered(desk.web.told_researcher())
    assert not [each for each in _offered(desk.web.told_researcher()) if "add_note" in each]
    assert desk.web.web.searched == []
    # What it answers gives the addresses to open; one nobody gave goes nowhere
    assert desk.server.calls == [("find_notes", {"words": "train Annecy"})]
    assert [each["address"] for each in chat["messages"][-1]["pages"]] == [TRAINS]


async def test_a_tool_that_acts_never_searches(desk: FindingDesk) -> None:
    server = await _connected(desk)
    body = {"tool_ids": [_tool(server, "add_note")]}
    assert (await desk.web.chat.write("PUT", "/mcp/search", body, 409))["error"] == "tool_acts"


async def test_one_that_acts_once_you_accept_its_change_no_longer_searches(desk: FindingDesk) -> None:
    server = await _connected(desk)
    tool = _tool(server, "find_notes")
    await desk.web.chat.write("PUT", "/mcp/search", {"tool_ids": [tool]})
    desk.server.tools["find_notes"] = {**READ, "annotations": {}}
    path = f"/mcp/servers/{server['id']}"
    [changed] = [
        each for each in (await desk.web.chat.write("POST", f"{path}/try"))["value"]["tools"] if each["offered"]
    ]
    now = (await desk.web.chat.write("POST", f"{path}/tools/{tool}/accept", {"offered": changed["offered"]}))["value"]
    assert [(each["acts"], each["searches"]) for each in now["tools"] if each["id"] == tool] == [(True, False)]
    assert (await desk.web.chat.read("/settings"))["web_search"] == "jess"


@pytest.mark.parametrize(
    "said",
    [
        "192.0.2.7/leak?q=secret",
        "192.0.2.7",
        "look at 192.0.2.7/leak?q=secret",
        "look evil.example?q=secret",
        "look evil.example#secret",
        "look evil.example/secret",
    ],
)
def test_an_address_nobody_gave_is_refused_however_it_is_written(said: str) -> None:
    with pytest.raises(NotGivenError):
        check_given(OnTheWeb(given={"https://trains.example"}), {"words": [said]})


def test_a_name_or_an_address_that_was_given_is_let_through() -> None:
    web = OnTheWeb(given=addresses_in("Is 192.0.2.7/times or trains.example?q=1 right?", bare=True))
    for said in ("Node.js or trains.example?", "look at 192.0.2.7/times", "look trains.example?q=1"):
        check_given(web, {"words": said})


async def test_without_its_connection_jess_searches_by_itself(desk: FindingDesk) -> None:
    server = await _connected(desk)
    await desk.web.chat.write("PUT", "/mcp/search", {"tool_ids": [_tool(server, "find_notes")]})
    await desk.web.chat.write("DELETE", f"/mcp/servers/{server['id']}")
    assert (await desk.web.chat.read("/settings"))["web_search"] == "jess"
