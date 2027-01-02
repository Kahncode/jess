"""What you do while Jess replies (features §9b, D96, D102): write, take back, stop, answer; and the keys you paste."""

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from psycopg import sql

from jess.commands.effects.your_words import your_words
from jess.db.database import Database
from jess.settings import JessSettings
from tests.agent_run import rows
from tests.chat_desk import ChatDesk, chat_desk, until, words_of
from tests.conftest import ScratchDatabase
from tests.fake_openrouter import calls, calls_all, says
from tests.items import item, space

WHICH = {
    "template": "choose",
    "title": "Which day?",
    "options": [{"key": "thu", "label": "Thursday"}, {"key": "fri", "label": "Friday"}],
}
FILL_IN = {"template": "fill_in", "title": "Which day?", "field": {"label": "Day", "kind": "text"}}


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[ChatDesk]:
    async with chat_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


def said(asked: dict[str, Any]) -> str:
    return "\n".join(words_of(each) for each in asked["messages"])


async def test_what_you_send_between_two_tool_calls_is_in_the_next_request_and_can_be_taken_back_until_then(
    desk: ChatDesk,
) -> None:
    gate = asyncio.Event()
    searching = calls("items_search", gate=gate, text="plumber")
    desk.outside.answers = [searching, says("Only the open ones, then")]
    sent = await desk.say("Find the plumber")
    await asyncio.wait_for(searching.asked.wait(), 10)
    chat_id = sent["chat_id"]
    kept, regretted = await desk.say("Only open ones", chat_id), await desk.say("Never mind", chat_id)
    assert (kept["waits"], kept["run_id"]) == (True, sent["run_id"])
    await desk.write("DELETE", f"/chats/{chat_id}/messages/{regretted['message_id']}")

    gate.set()
    await desk.replied()

    assert "Only open ones" in said(desk.asked())
    assert "Only open ones" not in said(desk.asked(0))
    assert "Never mind" not in said(desk.asked())
    assert len(desk.outside.calls) == 2
    refused = await desk.write("DELETE", f"/chats/{chat_id}/messages/{kept['message_id']}", status=409)
    assert refused["error"] == "already_read"


async def test_what_you_send_after_the_last_step_starts_the_next_turn(desk: ChatDesk) -> None:
    gate = asyncio.Event()
    desk.outside.answers = [says("Good morning", gate=gate), says("It rains")]
    sent = await desk.say("Hello")
    async with desk.follow(sent["run_id"]) as events:
        await until(events, "tokens")
    await desk.say("And the weather?", sent["chat_id"])

    gate.set()
    await desk.replied()

    replies = [each["text"] for each in (await desk.read(f"/chats/{sent['chat_id']}"))["messages"]]
    assert replies == ["Hello", "And the weather?", "Good morning", "It rains"]
    assert "And the weather?" in said(desk.asked())


async def test_stop_ends_the_turn_and_its_next_write_never_happens(desk: ChatDesk) -> None:
    async with desk.work.transaction() as session:
        item_id = (await item(session, "Call the plumber", space_id=await space(session, "Home"))).id
    gate = asyncio.Event()
    renaming = calls("items_change", gate=gate, item_id=str(item_id), title="Renamed")
    desk.outside.answers = [renaming, says("Renamed")]
    sent = await desk.say("Rename it")
    await asyncio.wait_for(renaming.asked.wait(), 10)

    await desk.write("POST", f"/runs/{sent['run_id']}/stop")
    gate.set()
    await desk.replied()

    assert (await desk.read(f"/items/{item_id}"))["title"] == "Call the plumber"
    chat = await desk.read(f"/chats/{sent['chat_id']}")
    assert (chat["replying"], chat["messages"][-1]["ended"]) == (None, "stopped")
    assert await rows(desk.work, "tool_calls", UUID(sent["run_id"])) == []


async def _asked(
    desk: ChatDesk, chat_id: str | None = None, question: dict[str, Any] = WHICH
) -> tuple[dict[str, Any], dict[str, Any]]:
    """A chat whose turn asked which day, and its card."""
    desk.outside.answers = [calls("ask_user", card=question), says("Done")]
    sent = await desk.say("Plan the plumber", chat_id)
    async with desk.follow(sent["run_id"]) as events:
        await until(events, "question")
    chat = await desk.read(f"/chats/{sent['chat_id']}")
    assert chat["question"]["payload"]["title"] == "Which day?"
    assert (await desk.read("/chats"))["chats"][0]["state"] == "question"
    return sent, chat["question"]


async def test_a_question_waits_in_the_chat_and_the_turn_goes_on_with_your_answer(desk: ChatDesk) -> None:
    sent, card = await _asked(desk)

    answer = {"version": card["version"], "answer": {"template": "choose", "option": "fri"}}
    await desk.write("POST", f"/decisions/{card['id']}/answer", answer)
    await desk.replied()

    assert '"answer":"Friday"' in said(desk.asked()).replace(" ", "")
    chat = await desk.read(f"/chats/{sent['chat_id']}")
    assert (chat["question"], len(chat["messages"]), chat["messages"][-1]["text"]) == (None, 2, "Done")


async def test_writing_something_else_drops_the_question(desk: ChatDesk) -> None:
    sent, card = await _asked(desk)

    await desk.say("Forget the plumber", sent["chat_id"])
    await desk.replied()

    assert (await desk.read(f"/decisions/{card['id']}"))["state"] == "dismissed"
    assert "Forget the plumber" in said(desk.asked())
    assert len(desk.outside.calls) == 2


@pytest.mark.parametrize(
    ("question", "given", "own_words"),
    [
        (WHICH, {"template": "choose", "option": "thu"}, ""),
        (FILL_IN, {"template": "fill_in", "value": "Thursday"}, "Thursday"),
    ],
    ids=["choose", "fill in"],
)
async def test_a_question_whose_turn_was_cut_with_its_process_starts_a_turn_with_your_answer(
    desk: ChatDesk, question: dict[str, Any], given: dict[str, Any], own_words: str
) -> None:
    """Of its message, only what you typed is your own words."""
    sent, card = await _asked(desk, question=question)
    await asyncio.wait_for(desk.turns.close(), 10)

    answer = {"version": card["version"], "answer": given}
    await desk.write("POST", f"/decisions/{card['id']}/answer", answer)
    await desk.replied()

    assert "Which day? Thursday" in said(desk.asked())
    chat = await desk.read(f"/chats/{sent['chat_id']}")
    assert [each["ended"] for each in chat["messages"]] == [None, "interrupted", None, "answer"]
    async with desk.work.transaction() as session:
        assert await your_words(session, UUID(chat["messages"][-1]["work"]["run_id"])) == [own_words]


# Invented, in the format of real ones
KEY = "sk-or-v1-" + "0f9b3c5d7e1a" * 5


async def test_a_pasted_key_is_in_no_table_no_log_and_no_request(
    desk: ChatDesk, migrated_database: ScratchDatabase, capfd: pytest.CaptureFixture[str]
) -> None:
    text = f"Use {KEY} for this"
    guide = {"id": KEY, "name": f"Guide {KEY}", "steps": [f"Paste {KEY}"], "step": 1, "last_test": f"{KEY} refused"}
    await desk.write("POST", "/chats", {"guide": guide})
    sent = await desk.say(text, guide=guide)
    await desk.replied()

    (found,) = sent["keys"]
    assert (found["name"], text[found["start"] : found["end"]]) == ("OpenRouter", KEY)
    chat = await desk.read(f"/chats/{sent['chat_id']}")
    assert chat["messages"][0]["text"] == "Use [key removed] for this"
    assert KEY not in b"".join(each.content for each in desk.outside.calls).decode()
    out, err = capfd.readouterr()
    assert KEY not in out + err
    with migrated_database.owner_connection() as owner:
        assert _tables_holding(owner, KEY) == []
        assert "messages" in _tables_holding(owner, "[key removed]")


def _tables_holding(owner: psycopg.Connection, words: str) -> list[str]:
    query = "SELECT relname FROM pg_class WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace"
    names = [name for (name,) in owner.execute(query)]
    holding = "SELECT count(*) FROM {} t WHERE strpos(t::text, %s) > 0"
    counted = {
        name: owner.execute(sql.SQL(holding).format(sql.Identifier(name)), (words,)).fetchone() for name in names
    }
    return [name for name, count in counted.items() if count != (0,)]


async def test_a_string_that_looks_random_is_held_until_you_send_it_anyway(desk: ChatDesk) -> None:
    text = "The code is q7Rk2ZpX9vLm4TcW8sNd"

    refused = await desk.write("POST", "/chats", {"text": text}, status=409)

    assert "might_be_a_key" in json.dumps(refused)
    assert '{"start": 12, "end": 32}' in json.dumps(refused)
    assert ((await desk.read("/chats"))["chats"], desk.outside.calls) == ([], [])
    chat = await desk.talk(text, send_anyway=True)
    assert chat["messages"][0]["text"] == text


async def test_an_answer_whose_markers_cant_be_read_is_asked_again_once_then_fails(desk: ChatDesk) -> None:
    desk.outside.answers = [says("On {{date:friday}}"), says("On {{date:2026-12-25}}")]
    chat = await desk.talk("When?")
    assert (chat["messages"][-1]["text"], len(desk.outside.calls)) == ("On {{date:2026-12-25}}", 2)

    desk.outside.answers = [says("On {{date:friday}}"), says("On {{day:friday}}"), says("Never asked")]
    chat = await desk.talk("Sure?", chat["id"])
    reply = chat["messages"][-1]
    assert (reply["ended"], reply["reason"]["code"], reply["text"]) == ("failed", "invalid_output", "")
    assert len(desk.outside.calls) == 4


async def test_a_reply_the_provider_refuses_says_why_it_stopped(desk: ChatDesk) -> None:
    desk.outside.answers = [402]
    chat = await desk.talk("Hello")
    reply = chat["messages"][-1]
    assert (reply["ended"], bool(reply["reason"]["words"])) == ("failed", True)
    await desk.models.wake()
    desk.outside.answers = [says("Here")]
    await desk.talk("Again?", chat["id"])
    assert "Hello" in said(desk.asked())


async def test_what_you_wrote_after_a_reply_that_failed_is_kept_even_when_it_was_asked_about(desk: ChatDesk) -> None:
    desk.outside.answers = [402]
    chat = await desk.talk("Hello")
    await desk.models.wake()
    sent, card = await _asked(desk, chat["id"])
    answer = {"version": card["version"], "answer": {"template": "choose", "option": "fri"}}
    await desk.write("POST", f"/decisions/{card['id']}/answer", answer)
    await desk.replied()

    await desk.talk("Thanks", sent["chat_id"])

    read = said(desk.asked())
    assert [read.count(each) for each in ("Hello", "Plan the plumber", '"Friday"', "Done", "Thanks")] == [1] * 5


async def test_a_chat_goes_on_after_a_stop_at_a_question_asked_beside_another_tool(desk: ChatDesk) -> None:
    both = calls_all(("items_search", {"text": "plumber"}), ("ask_user", {"card": WHICH}))
    desk.outside.answers = [both, says("Here I am")]
    sent = await desk.say("Plan the plumber")
    async with desk.follow(sent["run_id"]) as events:
        await until(events, "question")
    await desk.write("POST", f"/runs/{sent['run_id']}/stop")
    await desk.replied()

    chat = await desk.talk("Go on", sent["chat_id"])

    assert (chat["messages"][-1]["ended"], chat["messages"][-1]["text"]) == ("answer", "Here I am")
    results = [each["tool_call_id"] for each in desk.asked()["messages"] if each["role"] == "tool"]
    assert sorted(results) == ["call-1", "call-2"]


async def test_questions_that_cant_be_asked_count_toward_the_most_requests_of_a_turn(
    desk: ChatDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("jess.agents.loop.MOST_REQUESTS", 3)
    desk.outside.answers = [*(calls("ask_user", card={}) for _ in range(4)), says("Never asked")]

    chat = await desk.talk("Plan the plumber")

    reply = chat["messages"][-1]
    assert (reply["ended"], reply["reason"]["code"]) == ("failed", "too_many_steps")
    assert len(desk.outside.calls) == 3
