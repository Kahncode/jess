"""Your other agents by MCP (features §18b): a real client over `/mcp`, end to end, and what a run makes of its words."""

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest
from fastapi import FastAPI
from httpx2 import AsyncClient

from jess.api.main import create_app
from jess.db.database import Database
from jess.settings import JessSettings
from tests.agent_keys_desk import as_agent, by_mcp, make_key, once, said
from tests.chat_desk import chat_desk
from tests.conftest import write_headers
from tests.fake_openrouter import calls, says
from tests.items import item, space
from tests.outside_desk import tainted


@pytest.fixture
async def app(settings: JessSettings) -> AsyncIterator[FastAPI]:
    app = create_app(settings)
    yield app
    await app.state.database.close()


async def test_a_client_adds_marks_done_and_reads_and_you_undo_one(
    app: FastAPI, api: AsyncClient, database: Database, user_id: UUID
) -> None:
    async with database.transaction(user_id=user_id) as session:
        work = await space(session, "Work")
        project = await item(session, "Invoices", space_id=work, preset="project", body="For Contoso.")
        task = await item(session, "Fix the export", parent_id=project.id)
    made = await make_key(api, work)

    async with by_mcp(app, made["secret"]) as client:
        added = await client.call_tool(
            "add_task", {"title": "Renew the certificate", "parent_id": str(project.id), "once": "a"}
        )
        again = await client.call_tool(
            "add_task", {"title": "Renew the certificate", "parent_id": str(project.id), "once": "a"}
        )
        done = await client.call_tool("finish_task", {"item_id": str(task.id), "once": "b"})
        read = await client.call_tool("read_task", {"item_id": str(project.id)})
        wrong = await client.call_tool("update_task", {"item_id": str(task.id), "once": "c", "owner": "jess"})

    assert added.structured_content == again.structured_content
    assert read.structured_content["notes"] == "For Contoso."
    states = {each["title"]: (each["status"], each["waiting_for_yes"]) for each in read.structured_content["under"]}
    assert states == {"Fix the export": ("done", False), "Renew the certificate": ("not_started", True)}
    assert wrong.is_error
    assert "owner" in said(wrong)

    query = {"agent_key_id": made["key"]["id"]}
    entries = (await api.get("/api/activity", params=query)).json()["entries"]
    assert [(each["actor"], each["agent"], each["undo"]) for each in entries] == [
        ("agent", "Claude Code", "available")
    ] * 2
    lately = (await api.get(f"/api/agents/{made['key']['id']}")).json()["lately"]
    assert [each["waiting"] for each in lately] == [False, True]

    undone = await api.post(f"/api/activity/{done.structured_content['change_set_id']}/undo", headers=write_headers())
    assert undone.status_code == 200, undone.text
    assert (await api.get(f"/api/items/{task.id}")).json()["status"] == "not_started"


async def test_a_key_is_offered_the_tools_of_its_rights_and_refused_the_rest(
    app: FastAPI, api: AsyncClient, database: Database, user_id: UUID
) -> None:
    async with database.transaction(user_id=user_id) as session:
        work = await space(session, "Work")
    made = await make_key(api, work, can_add=False, can_update=False)

    async with by_mcp(app, made["secret"]) as client:
        offered = {tool.name for tool in (await client.list_tools()).tools}
        refused = await client.call_tool("add_task", {"title": "Renew", "once": "a"})
        await api.delete(f"/api/agents/{made['key']['id']}", headers=write_headers())
        async with as_agent(app, made["secret"]) as agent:
            removed = await agent.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})

    assert offered == {"find_tasks", "read_task"}
    assert refused.is_error
    assert removed.status_code == 401


async def test_a_run_that_reads_what_an_untrusted_key_wrote_is_tainted(  # noqa: PLR0913, PLR0917 - fixtures
    settings: JessSettings, app: FastAPI, api: AsyncClient, database: Database, user_id: UUID, tmp_path: Path
) -> None:
    async with chat_desk(settings, database, user_id, tmp_path) as desk:
        async with desk.work.transaction() as session:
            work = await space(session, "Work")
        for trusted in (True, False):
            made = await make_key(api, work, trusted=trusted)
            async with as_agent(app, made["secret"]) as agent:
                answer = await agent.post("/api/agent/items", json={"title": "Renew the certificate"}, headers=once())
            desk.outside.answers = [calls("items_read", item_id=answer.json()["item_id"]), says("Read")]
            chat = await desk.talk("What is it?")
            assert await tainted(desk.work, chat["id"]) is not trusted
