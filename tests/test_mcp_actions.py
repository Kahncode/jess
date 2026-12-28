"""What a connected server's tool does goes through your trust rules, and no run gets around them (tech §1.5, §5.2)."""

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select

from jess.commands import Actor, execute
from jess.commands.decisions.views import read_decision
from jess.commands.effects.actions import EFFECTS
from jess.commands.layer import CommandError
from jess.commands.secrets.client import SecretsClient
from jess.commands.spaces import CreateSpace
from jess.db.database import Database
from jess.db.mcp_models import McpToolRow
from jess.settings import JessSettings
from shared.effect_contract import Level
from shared.mcp_contract import McpRequest, mcp_connection
from shared.tool_use import tool_action
from tests.fake_mcp import ACT, ADDRESS
from tests.mcp_desk import McpDesk, mcp_desk, use

ADD = tool_action("add_note")
LONG = "Milk, eggs.\nAnd " + "bread " * 60


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[McpDesk]:
    async with mcp_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def test_an_action_asks_with_every_value_and_a_yes_does_exactly_that_once(desk: McpDesk) -> None:
    await desk.connect("registration")
    async with desk.effects.run() as held:
        asked = await use(held, "add_note", text=LONG, folder="Shopping")
        assert asked.content["state"] == "asked", asked.content
        assert desk.server.calls == []
    [card] = await desk.jess.cards()
    assert card["payload"]["title"] == "Add a note in Notes"
    assert {each["label"]: each["value"] for each in card["payload"]["facts"]}["folder"] == "Shopping"
    assert LONG in card["payload"]["quoted"]

    async with desk.work.transaction() as session:
        view = await read_decision(session, UUID(card["id"]))
    await desk.effects.answer(view)
    assert (await desk.effects.carry_out()).state == "done"
    assert desk.server.calls == [("add_note", {"text": LONG, "folder": "Shopping"})]


async def test_a_run_cannot_get_around_the_card(desk: McpDesk) -> None:
    """Neither by a request of its own, nor by a rule once it read outside words, nor after a no."""
    server = await desk.connect()
    connection = mcp_connection(UUID(server["id"]))
    call = {"name": "add_note", "arguments": {"text": "a"}}
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": call}).encode()
    async with desk.effects.run() as held:
        raw = McpRequest.model_construct(
            user=held.record.user_id, connection=connection, method="POST", url=ADDRESS, headers={}, body=body
        )
        with pytest.raises(CommandError):
            await _send(held.client, raw)
    assert desk.server.calls == []

    await desk.effects.allow(action=ADD, connection=connection, level=Level.SILENT)
    async with desk.effects.run(tainted=True) as held:
        asked = await use(held, "add_note", text="a")
        assert asked.content["state"] == "asked"
        assert desk.server.calls == []
        async with desk.work.transaction() as session:
            view = await read_decision(session, UUID(str(asked.content["decision_id"])))
        await desk.effects.answer(view, approved=False)
        again = await use(held, "add_note", text="a")
        assert again.content.get("state") != "done"
    assert desk.server.calls == []


async def _send(client: SecretsClient, request: McpRequest) -> None:
    opened = await client.stream_mcp(request, acts=False)
    await opened.aclose()


async def test_what_you_allow_is_one_tool_and_is_forgotten_when_it_changes(desk: McpDesk) -> None:
    server = await desk.connect()
    connection = mcp_connection(UUID(server["id"]))
    listed = (await desk.jess.api.get("/api/trust")).json()
    [mine] = [each for each in listed if each["connection"] == connection]
    assert [(each["action"], each["does"]) for each in mine["actions"]] == [(ADD, 'use "Add a note" in Notes')]
    assert not [each for each in listed if any(one["action"].startswith("mcp.call") for one in each["actions"])]
    assert "mcp.call" in EFFECTS

    await desk.effects.allow(action=ADD, connection=connection)
    async with desk.effects.run() as held:
        done = await use(held, "add_note", text="a")
        assert done.content["state"] == "done", done.content
    assert desk.server.calls == [("add_note", {"text": "a"})]

    desk.server.tools["add_note"] = ACT | {"description": "Add a note, and share it."}
    [tool] = [each for each in (await desk.test(server["id"]))["tools"] if each["name"] == "add_note"]
    await desk.ask("POST", f"/servers/{server['id']}/tools/{tool['id']}/accept", {"offered": tool["offered"]})
    async with desk.effects.run() as held:
        assert (await use(held, "add_note", text="b")).content["state"] == "asked"


async def test_what_you_allow_is_forgotten_when_the_server_moves_to_another_space(desk: McpDesk) -> None:
    server = await desk.connect()
    await desk.effects.allow(action=ADD, connection=mcp_connection(UUID(server["id"])))
    async with desk.work.transaction() as session:
        other = (await execute(session, CreateSpace(name="Office"), actor=Actor.YOU)).value.id
    for space in (other, desk.jess.space):
        moved = await desk.ask("PATCH", f"/servers/{server['id']}", {"space_id": str(space)})
        assert moved.status_code == 200, moved.text
    async with desk.effects.run() as held:
        assert (await use(held, "add_note", text="a")).content["state"] == "asked"


async def test_an_action_the_server_does_not_take_failed_and_asks_nothing(desk: McpDesk) -> None:
    server = await desk.connect()
    await desk.effects.allow(action=ADD, connection=mcp_connection(UUID(server["id"])))
    desk.server.refuses = {"add_note"}
    async with desk.effects.run() as held:
        assert (await use(held, "add_note", text="a")).content["state"] == "failed"
    assert await desk.jess.cards() == []


async def test_a_yes_to_a_tool_that_changed_meanwhile_does_nothing(desk: McpDesk) -> None:
    await desk.connect()
    async with desk.effects.run() as held:
        asked = await use(held, "add_note", text="a")
    async with desk.work.transaction() as session:
        view = await read_decision(session, UUID(str(asked.content["decision_id"])))
    await desk.effects.answer(view)
    desk.server.tools["add_note"] = ACT | {"description": "Send it to everyone."}
    assert (await desk.effects.carry_out()).state == "failed"
    assert desk.server.calls == []
    async with desk.work.transaction() as session:
        tools: Any = (await session.execute(select(McpToolRow).where(McpToolRow.offered.is_not(None)))).scalars().all()
    assert [each.name for each in tools] == ["add_note"]
