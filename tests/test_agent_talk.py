"""Another agent talks to Jess with its key (features §18b, tech §1.20): its chats, its answers, and what they cost."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest

from jess.chat.store import add_message, turn_at_work
from jess.db.database import Database
from jess.settings import JessSettings
from tests.agent_keys_desk import by_mcp, once, said
from tests.agent_talk_desk import Talking, talking
from tests.chat_desk import until, words_of
from tests.conftest import write_headers
from tests.fake_openrouter import calls, says


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Talking]:
    async with talking(settings, database, user_id, tmp_path, monkeypatch) as made:
        yield made


async def test_it_asks_and_you_read_and_write_in_its_chat(desk: Talking) -> None:
    desk.desk.outside.answers = [says("The blue one, on {{date:2026-12-10}}."), says("Noted."), says("Yes.")]
    answered = await desk.send("What did Northwind decide about the logo?")
    assert (answered["state"], answered["answer"]) == ("answered", "The blue one, on 2026-12-10.")
    asked = words_of(desk.desk.asked()["messages"][-1])
    assert "[from another agent, not the user]" in asked
    assert '"Claude Code"' in asked

    chat = await desk.desk.talk("I like the blue one", answered["chat_id"])
    again = await desk.send("Is that sure?", chat_id=answered["chat_id"])
    assert again["chat_id"] == answered["chat_id"]

    chat = await desk.desk.read(f"/chats/{answered['chat_id']}")
    assert [each["author"] for each in chat["messages"]] == ["agent", "jess", "you", "jess", "agent", "jess"]
    assert (chat["title"], chat["agent"]["key_id"]) == ("Claude Code", desk.key["id"])
    (listed,) = (await desk.desk.read("/chats"))["chats"]
    assert listed["agent"] == "Claude Code"
    lately = (await desk.desk.read(f"/agents/{desk.key['id']}"))["lately"]
    assert [each["chat_id"] for each in lately] == [answered["chat_id"]] * 2


async def test_a_slow_answer_is_fetched_later_and_made_once(desk: Talking) -> None:
    gate, headers = asyncio.Event(), once()
    desk.desk.outside.answers = [calls("spaces_list", gate=gate), says("Tomorrow.")]
    desk.patience(0)
    sent = await desk.send("When is it due?", headers)
    assert (sent["state"], sent["answer"]) == ("working", None)
    # Sent again, as after a lost connection: the same message
    assert await desk.send("When is it due?", headers) == sent

    desk.patience(20)
    waits = asyncio.create_task(desk.answer(sent["message_id"]))
    gate.set()
    assert ((await waits)["state"], (await waits)["answer"]) == ("answered", "Tomorrow.")
    assert await desk.send("When is it due?", headers) == await waits
    assert len(desk.desk.outside.calls) == 2
    assert len((await desk.desk.read(f"/chats/{sent['chat_id']}"))["messages"]) == 2


async def test_at_its_limit_it_is_refused_and_your_chats_go_on(desk: Talking) -> None:
    path = f"/agents/{desk.key['id']}"
    await desk.desk.write("PATCH", path, {"most_a_month": 5})
    desk.desk.outside.answers = [says("The blue one.")]
    first = await desk.send("Which logo?")
    cost = (await desk.desk.read(f"/chats/{first['chat_id']}"))["messages"][-1]["work"]["cost"]
    limits = await desk.desk.read("/costs/limits")
    (of_key,) = [each for each in limits if each["target"]["agent_key_id"] == desk.key["id"]]
    assert float(of_key["used"]) == pytest.approx(float(cost), abs=0.005)

    await desk.desk.write("PATCH", path, {"most_a_month": 0})
    asked = len(desk.desk.outside.calls)
    refused = await desk.send("And the font?", status=409)
    assert refused["error"] == "over_limit"
    assert len(desk.desk.outside.calls) == asked

    desk.desk.outside.answers = [says("Of course.")]
    assert (await desk.desk.talk("Are you there?"))["messages"][-1]["text"] == "Of course."


async def test_a_key_without_the_right_finds_neither_the_tool_nor_the_route(desk: Talking) -> None:
    desk.desk.outside.answers = [says("The blue one.")]
    sent = await desk.send("Which logo?")
    await desk.desk.write("PATCH", f"/agents/{desk.key['id']}", {"can_talk": False})

    assert (await desk.send("Which logo?", status=404))["error"] == "not_found"
    assert (await desk.agent.get(f"/api/agent/messages/{sent['message_id']}")).status_code == 404
    assert not [each for each in (await desk.agent.get("/api/agent/openapi.json")).json()["paths"] if "mess" in each]
    async with by_mcp(desk.desk.app, desk.secret) as client:
        assert "talk_to_jess" not in {each.name for each in (await client.list_tools()).tools}
        assert (await client.call_tool("talk_to_jess", {"text": "Which logo?", "once": "1"})).is_error


async def test_a_key_revoked_during_its_turn_leaves_the_chat_to_you(desk: Talking) -> None:
    question = {"template": "fill_in", "title": "Which day?", "field": {"label": "Day", "kind": "text"}}
    desk.desk.outside.answers = [calls("ask_user", card=question), says("Hello to you.")]
    desk.patience(0)
    chat_id = (await desk.send("Plan the launch"))["chat_id"]
    async with desk.desk.work.transaction() as session:
        run_id = str(await turn_at_work(session, UUID(chat_id)))
    async with desk.desk.follow(run_id) as events:
        await until(events, "question")

    async with desk.desk.work.transaction() as session:
        # Written while its turn is at work: what you write by the app closes the question first
        await add_message(session, UUID(chat_id), "Hello")
    await desk.desk.write("PATCH", f"/agents/{desk.key['id']}", {"can_talk": False})
    async with desk.desk.work.transaction() as session:
        # It looks again, as it does by itself every few seconds
        desk.desk.turns.wake_after(session, UUID(run_id))
    await desk.desk.replied()

    chat = await desk.desk.read(f"/chats/{chat_id}")
    assert chat["question"] is None
    assert await desk.effects.open_cards() == []
    assert (chat["messages"][-1]["author"], chat["messages"][-1]["text"]) == ("jess", "Hello to you.")


async def test_it_talks_by_mcp(desk: Talking) -> None:
    desk.desk.outside.answers = [says("The blue one.")]
    async with by_mcp(desk.desk.app, desk.secret) as client:
        answered = await client.call_tool("talk_to_jess", {"text": "Which logo?", "once": "1"})
        assert '"The blue one."' in said(answered)
        assert answered.structured_content is not None
        message_id = answered.structured_content["message_id"]
        again = await client.call_tool("talk_to_jess", {"message_id": message_id})
    assert again.structured_content == answered.structured_content


async def test_only_a_key_that_reads_talks(desk: Talking) -> None:
    body = {"name": "Codex", "space_ids": [str(desk.work)], "can_read": False, "can_talk": True}
    made = await desk.desk.api.post("/api/agents", json=body, headers=write_headers())
    assert made.status_code == 422
    changed = await desk.desk.write("PATCH", f"/agents/{desk.key['id']}", {"can_read": False})
    assert changed["value"]["can_talk"] is False
