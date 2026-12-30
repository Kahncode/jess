"""What a key can reach, whole (tech §1.20): every route, tool and command, listed. A new one is closed until it is here."""

from uuid import UUID

import pytest
from fastapi.routing import iter_route_contexts
from httpx2 import AsyncClient

from jess.api.agent_tools import TOOLS
from jess.api.guard import agents_right
from jess.api.main import create_app
from jess.commands import COMMANDS, Actor
from jess.commands.layer import ChangeSetRow, recording
from jess.commands.refused import NotForAgentsError
from jess.db.agent import Agent, enter_as_agent
from jess.db.database import Database
from jess.settings import JessSettings
from tests.agent_keys_desk import as_agent, make_key, once
from tests.items import space

ROUTES = {
    ("GET", "/api/agent", "any"),
    ("GET", "/api/agent/openapi.json", "any"),
    ("GET", "/api/agent/items", "read"),
    ("POST", "/api/agent/items", "add"),
    ("GET", "/api/agent/items/{item_id}", "read"),
    ("PATCH", "/api/agent/items/{item_id}", "update"),
    ("POST", "/api/agent/items/{item_id}/done", "update"),
    ("PUT", "/api/agent/items/{item_id}/working", "update"),
    ("DELETE", "/api/agent/items/{item_id}/working", "update"),
    ("POST", "/api/agent/messages", "talk"),
    ("GET", "/api/agent/messages/{message_id}", "talk"),
}
MCP_TOOLS = {
    ("find_tasks", "read"),
    ("read_task", "read"),
    ("add_task", "add"),
    ("update_task", "update"),
    ("finish_task", "update"),
    ("work_on_task", "update"),
    ("talk_to_jess", "talk"),
}
# The question to you is raised by Jess, about what was added: no agent writes it
OPEN_COMMANDS = {
    "agents.add_item": "add",
    "agents.update_item": "update",
    "agents.note_work": "update",
    "agents.stop_work": "update",
    "items.complete": "update",
    "decisions.raise": "ask_you",
}


async def test_a_key_reaches_these_routes_and_tools_alone(
    settings: JessSettings, database: Database, user_id: UUID, api: AsyncClient
) -> None:
    async with database.transaction(user_id=user_id) as session:
        work = await space(session, "Work")
    made = await make_key(api, work, trusted=True, can_talk=True)
    app = create_app(settings)
    routes = [each for each in iter_route_contexts(app.router.routes) if each.endpoint and each.path]
    of_api = [(method, each.path, each) for each in routes for method in each.methods or () if "/api" in str(each.path)]

    marked = {(method, path, agents_right(each.endpoint)) for method, path, each in of_api}
    assert {each for each in marked if each[2] is not None} == ROUTES
    assert {(tool.name, tool.right) for tool in TOOLS} == MCP_TOOLS

    # All the rest is not there, for a key that has every right: your cards, rules, settings, secrets and keys
    opened = {(method, path) for method, path, _ in ROUTES}
    app.state.agent_limit = type(app.state.agent_limit)(10_000)
    async with as_agent(app, made["secret"]) as agent:
        for method, path, _ in of_api:
            if (method, path) not in opened:
                address = str(path).replace("{", "").replace("}", "")
                answer = await agent.request(method, address, headers=once())
                assert (answer.status_code, answer.json()["error"]) == (404, "not_found"), (method, path)
    await app.state.database.close()


async def test_no_command_but_these_runs_for_an_agent(database: Database, user_id: UUID) -> None:
    """Whatever route, tool or code asks: no answer to a card, no rule, no setting, no secret, no undo."""
    opened = {name: each.agents_right.value for name, each in COMMANDS.items() if each.agents_right is not None}
    assert opened == OPEN_COMMANDS

    async with database.transaction(user_id=user_id) as session:
        every = Agent(UUID(int=1), "Claude Code", True, True, True, True, trusted=True, space_ids=())  # noqa: FBT003
        await enter_as_agent(session, every)
        for name in COMMANDS:
            for actor in Actor:
                if (actor is Actor.AGENT) != (opened.get(name) in {"add", "update"}) or name not in opened:
                    if name == "decisions.raise" and actor is not Actor.AGENT:
                        continue
                    with pytest.raises(NotForAgentsError):
                        async with recording(session, ChangeSetRow(actor=actor, summary="", command=name)):
                            pytest.fail(f"{name} ran for an agent")
        with pytest.raises(NotForAgentsError):
            async with recording(
                session, ChangeSetRow(actor=Actor.AGENT, summary="", command="items.complete", undoes=UUID(int=2))
            ):
                pytest.fail("An agent undid something")
