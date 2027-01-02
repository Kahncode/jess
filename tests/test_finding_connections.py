"""Connecting an app by asking for it (features §18b, tech §5.2, D179), on an invented web."""

import json
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select

from jess.commands.mcp.finding.found import DraftedConnections, kept_of
from jess.db.database import Database
from jess.db.mcp_models import FoundRow
from jess.settings import DataSettings, JessSettings
from jess.tools.executor import call_tool
from tests.agent_run import agent_run
from tests.brain_desk import data_folder
from tests.conftest import ScratchDatabase
from tests.fake_mcp import ADDRESS, HOST
from tests.fake_openrouter import Reply, calls, says
from tests.finding_desk import ELSEWHERE, GUIDE, FindingDesk, drafted, finding_desk, writes
from tests.mcp_desk import offered
from tests.test_chat_cards import about, answer, asked, shown, states

SEARCHES, OPENS = calls("web_search", query="Ledgerly MCP server"), calls("web_open", address=GUIDE)
ASKED = "Connect my Ledgerly"


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    """With the folder that holds the skills."""
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data_folder(tmp_path))})


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[FindingDesk]:
    async with finding_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


def _proposes(told: str) -> Reply:
    """The chat's model, once it was told what was found."""
    return calls("connections_propose", id=re.findall(r'\\?"id\\?":\s*\\?"([0-9a-f-]{36})', told)[-1])


async def _in_a_chat(desk: FindingDesk, *steps: Reply, chat_id: str | None = None) -> dict[str, Any]:
    chat = desk.web.chat
    chat.outside.answers = [calls("connections_find", wanted="Ledgerly"), *steps, _proposes, says("It is on the card.")]
    return await chat.talk(ASKED, chat_id)


async def test_asking_in_a_chat_ends_in_a_working_connection(desk: FindingDesk) -> None:
    chat = await _in_a_chat(desk, SEARCHES, OPENS, writes(drafted()))

    [shown] = chat["connections"]
    found = shown["found"]
    assert (found["name"], found["address"], found["page"], found["ways"]) == ("Ledgerly", ADDRESS, GUIDE, ["key"])
    assert (found["other_domains"], found["new_domains"], found["unchecked_domains"]) == ([], [], [])
    assert (shown["state"], shown["card"]["state"]) == ("found", "open")
    listed = await desk.web.chat.read("/chats")
    assert [each["state"] for each in listed["chats"]] == ["question"]
    # Before your yes it was asked how it lets in, with nothing of yours, and there is no connection
    assert desk.server.requests
    assert not [each for each in desk.server.requests if "authorization" in each.headers]
    assert await desk.web.chat.read("/mcp/servers") == []

    server = await desk.finish(await desk.yes(shown))
    assert (server["health"], server["space_id"]) == ("working", str(desk.space))
    async with agent_run(desk.web.chat.work, desk.web.chat.models.secrets) as held:
        assert any("find_notes" in each for each in await offered(held))
    [connected] = (await desk.web.chat.read(f"/chats/{chat['id']}"))["connections"]
    assert (connected["state"], connected["server_id"]) == ("connected", server["id"])
    assert connected["card"]["state"] != "open"
    assert (await desk.yes(shown, status=409))["error"] == "nothing_found"


async def test_in_settings_the_address_of_a_server_needs_no_search(desk: FindingDesk) -> None:
    found = await desk.look(ADDRESS)
    assert (found["state"], found["found"]["address"], found["found"]["page"]) == ("found", ADDRESS, None)
    assert desk.web.chat.outside.calls == []
    assert desk.web.web.searched == []


async def test_an_address_that_is_not_on_its_page_is_refused(desk: FindingDesk) -> None:
    found = await desk.look(ASKED, SEARCHES, OPENS, writes(drafted(address=f"https://{HOST}/mcp/other")))
    assert (found["state"], found["found"]) == ("nothing", None)
    assert "isn't on the page" in found["why"]
    assert (await desk.yes(found, status=409))["error"] == "nothing_found"
    assert desk.server.requests == []


async def test_a_lookup_that_is_stopped_says_so(desk: FindingDesk) -> None:
    chat = desk.web.chat
    looking = await chat.write("POST", "/mcp/found", {"asked": ASKED})
    async with chat.work.transaction() as session:
        run_id = (await session.execute(select(FoundRow.run_id))).scalar_one()
    await chat.write("POST", f"/runs/{run_id}/stop")
    found = await chat.read(f"/mcp/found/{looking['id']}")
    assert (looking["state"], found["state"]) == ("looking", "nothing")
    assert found["why"]


async def test_a_page_that_was_not_opened_is_no_source(desk: FindingDesk) -> None:
    found = await desk.look(ASKED, SEARCHES, writes(drafted()))
    assert (found["state"], desk.server.requests) == ("nothing", [])


async def test_a_page_of_another_domain_is_said(desk: FindingDesk) -> None:
    opens = calls("web_open", address=ELSEWHERE)
    found = await desk.look(ASKED, SEARCHES, opens, writes(drafted(page=ELSEWHERE, site="ledgerly.example")))
    assert found["found"]["other_domains"] == ["example.com"]


async def test_a_domain_of_three_days_and_a_gateway_are_said(desk: FindingDesk) -> None:
    three_days_ago = (datetime.now(UTC) - timedelta(days=3)).date()
    desk.domains.registered = {"example.com": three_days_ago}
    found = (await desk.look(ASKED, SEARCHES, OPENS, writes(drafted(gateway=True))))["found"]
    assert [each["domain"] for each in found["new_domains"]] == ["example.com"]
    assert found["gateway"] is True


async def test_a_domain_whose_age_is_unknown_is_said(desk: FindingDesk) -> None:
    desk.domains.registered = None
    found = (await desk.look(ASKED, SEARCHES, OPENS, writes(drafted())))["found"]
    assert (found["new_domains"], found["unchecked_domains"]) == ([], ["example.com"])


async def test_one_you_said_no_to_comes_back_only_when_you_ask(desk: FindingDesk) -> None:
    chat = await _in_a_chat(desk, SEARCHES, OPENS, writes(drafted()))
    card = chat["connections"][0]["card"]
    answer = {"answer": {"template": "choose", "option": "later"}, "version": card["version"]}
    await desk.web.chat.write("POST", f"/decisions/{card['id']}/answer", answer)

    async with agent_run(desk.web.chat.work, desk.web.chat.models.secrets) as held:
        desk.web.chat.outside.answers = [SEARCHES, OPENS, writes(drafted())]
        options = json.loads(json.dumps((await call_tool(held, "connections_find", {"wanted": "Ledgerly"})).content))
        refused = await call_tool(held, "connections_propose", {"id": options["options"][0]["id"]})
        assert refused.content["error"] == "proposed_before"
    again = await _in_a_chat(desk, SEARCHES, OPENS, writes(drafted()))
    assert again["connections"][0]["card"]["state"] == "open"


async def test_what_a_chat_found_is_not_also_its_next_inbox_card(desk: FindingDesk) -> None:
    chat = desk.web.chat
    (card,) = await asked(chat, "the boiler")
    chat_id = await about(chat, card)
    found = await _in_a_chat(desk, SEARCHES, OPENS, writes(drafted()), chat_id=chat_id)
    await answer(chat, card)

    assert [each["card"]["state"] for each in found["connections"]] == ["open"]
    assert await shown(chat, chat_id) == states((card, "answered"))


def test_a_package_is_kept_only_as_its_page_has_it() -> None:
    page = "<pre>uvx ledgerly-mcp</pre> with LEDGERLY_KEY, on api.ledgerly.example"
    package = {"kind": "package", "address": "", "command": "uvx", "arguments": ["ledgerly-mcp"]}
    given = {"keys": ["LEDGERLY_KEY", "MADE_UP_KEY"], "hosts": ["api.ledgerly.example", "elsewhere.example"]}

    def keep(**more: Any) -> Any:  # noqa: ANN401
        draft = DraftedConnections.model_validate({"options": [drafted(**package | given | more)]})
        return kept_of(draft, {GUIDE: page})

    [found] = keep().options
    assert (found.package.name, found.package.keys) == ("ledgerly-mcp", ("LEDGERLY_KEY",))
    assert found.package.hosts == ("api.ledgerly.example",)
    assert keep(arguments=["ledgerly"]).options == []
    assert keep(command="docker", arguments=["run", "ledgerly-mcp"]).options == []


def test_a_package_that_starts_many_servers_is_another_for_each() -> None:
    def matter(server: str) -> str:
        starts = {"command": "npx", "arguments": ["-y", "remote-mcp", f"https://{server}.example.com/mcp"]}
        draft = DraftedConnections.model_validate({"options": [drafted(kind="package", address="", **starts)]})
        [found] = kept_of(draft, {GUIDE: "npx -y remote-mcp"}).options
        return found.matter()

    assert matter("work") == matter("work")
    assert matter("work") != matter("home")


async def test_what_you_type_may_be_no_configuration_and_no_key(desk: FindingDesk) -> None:
    pasted = json.dumps({"mcpServers": {"Ledger": {"url": ADDRESS, "headers": {"X-Key": "hunter2"}}}})
    for typed, code in ((pasted, "is_a_configuration"), ("Ledgerly sk-or-v1-" + "7c0e21ab" * 8, "key_in_answer")):
        assert (await desk.web.chat.write("POST", "/mcp/found", {"asked": typed}, 422))["error"] == code


def test_no_service_is_named_where_connections_are_found() -> None:
    """How one connects is looked up on the day: a name in here would be one more thing to keep right."""
    root = Path(__file__).parent.parent / "jess"
    finding = [
        *(root / "commands/mcp/finding").glob("*.py"),
        root / "commands/mcp/new_domains.py",
        root / "commands/mcp/searching.py",
        root / "agents/finding_connections.py",
        root / "agents/prompts/find-connection.md",
        root / "api/mcp_found.py",
        root / "tools/connections.py",
        root / "skills/shipped/connect/SKILL.md",
    ]
    named = re.compile(
        r"\b(notion|todoist|linear|github|gitlab|slack|jira|trello|asana|dropbox|stripe|hubspot|airtable|zapier|make\.com"
        r"|composio|pipedream|n8n|spotify|gmail|google|microsoft|outlook|brave|tavily|exa|kagi|perplexity|ledgerly)\b",
        re.IGNORECASE,
    )
    assert len(finding) > 8
    assert {each.name: found for each in finding if (found := named.findall(each.read_text("utf-8")))} == {}
