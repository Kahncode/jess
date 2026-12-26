"""Chats (tech §1.16, §4.5; features §9b): their turns, what the model reads, and what is left of them."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid7

import pytest
from sqlalchemy import select, text

from jess.chat.turns import Turns
from jess.commands.layer import Actor, ChangeSetRow, recording
from jess.db.database import Database
from jess.db.models import PlannedBlock
from jess.db.time_models import Run
from jess.settings import JessSettings
from tests.agent_run import rows
from tests.chat_desk import ChatDesk, chat_desk, until, words_of
from tests.fake_openrouter import END, SMALL, Reply, calls, event, says, words
from tests.items import item, space


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[ChatDesk]:
    async with chat_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def task(desk: ChatDesk, title: str) -> UUID:
    async with desk.work.transaction() as session:
        return (await item(session, title, space_id=await space(session, "Home"))).id


async def test_a_turn_acts_answers_and_the_next_one_reads_the_same_stable_part(desk: ChatDesk) -> None:
    item_id = await task(desk, "Call the plumber")
    home = (await desk.read(f"/items/{item_id}"))["space_id"]
    page = {"judging": "Promises come first.", "base_revision_id": None}
    await desk.write("PUT", "/agreement/working", {"together": "Ask me less.", **page})
    await desk.write("PUT", "/agreement/working", {"together": "Ask me more at home.", "space_id": home, **page})
    desk.outside.answers = [
        calls("items_change", item_id=str(item_id), title="Call the plumber on Friday"),
        says("Renamed. Due {{date:2026-12-25}}"),
        says("Nothing else"),
    ]

    chat = await desk.talk("Move it to Friday", item_ids=[str(item_id)])

    you, reply = chat["messages"]
    assert (you["text"], you["waits"], reply["ended"]) == ("Move it to Friday", False, "answer")
    assert reply["text"] == "Renamed. Due {{date:2026-12-25}}"
    assert [(each["tool"], each["status"]) for each in reply["work"]["tools"]] == [("items_change", "done")]
    assert float(reply["work"]["cost"]) == pytest.approx(0.00016)
    assert (await desk.read(f"/items/{item_id}"))["title"] == "Call the plumber on Friday"
    assert (chat["title"], chat["replying"], [each["id"] for each in chat["items"]]) == (
        "Move it to Friday",
        None,
        [str(item_id)],
    )

    # They would change the stable part, if that were made again
    yours = (await desk.read("/agreement/working"))["yours"]["revision_id"]
    changed = {"together": "Ask me nothing.", "judging": "", "base_revision_id": yours}
    await desk.write("PUT", "/agreement/working", changed)
    await desk.write("PUT", "/agreement/soul", {"body": "Be cheerful", "base_revision_id": None})
    await desk.talk("What else?", chat["id"])
    first, second, third = (desk.asked(n) for n in range(3))
    assert first["messages"][0] == second["messages"][0] == third["messages"][0]
    stable = words_of(first["messages"][0])
    assert 0 < stable.index("Ask me less.") < stable.index("Ask me more at home.")
    assert first["tools"] == second["tools"] == third["tools"]
    # What was said is a prefix of what comes next, so the provider's cache holds
    said = [[words_of(each) for each in asked["messages"]] for asked in (second, third)]
    assert said[1][: len(said[0])] == said[0]
    assert "Call the plumber" in "\n".join(words_of(each) for each in first["messages"])
    # What stayed true is not said again, what changed is
    assert "[scheduling rules]" not in said[1][-1]
    assert "on Friday" in said[1][-1]

    undone = await desk.write("POST", f"/activity/{reply['work']['change_set_id']}/undo", {})
    assert undone is not None
    assert [(each["title"], each["kind"]) for each in chat["changed"]] == [("Call the plumber on Friday", "changed")]
    after = await desk.read(f"/chats/{chat['id']}")
    assert (after["changed"], after["messages"][1]["work"]["change_set_id"]) == ([], None)
    assert (await desk.read(f"/items/{item_id}"))["title"] == "Call the plumber"


async def test_a_reply_goes_on_without_its_client_which_replays_it_without_loss(desk: ChatDesk) -> None:
    gate = asyncio.Event()
    desk.outside.answers = [says("Good morning", gate=gate)]
    sent = await desk.say("Hello")
    async with desk.follow(sent["run_id"]) as events:
        seen = await until(events, "tokens")

    gate.set()
    await desk.replied()

    async with desk.follow(sent["run_id"], after=seen[-1]["id"]) as events:
        rest = await until(events, "end")
    text = "".join(each["data"]["text"] for each in [*seen, *rest] if each["event"] == "tokens")
    assert text == "Good morning"
    assert rest[-1]["data"] == {"status": "finished"}
    ids = [each["id"] for each in [*seen, *rest[:-1]]]
    assert ids == list(range(1, len(ids) + 1))


async def test_a_turn_cut_with_its_process_keeps_what_it_said_and_the_next_answers_what_waits(desk: ChatDesk) -> None:
    desk.outside.answers = [says("Good morning", gate=asyncio.Event()), says("Here I am")]
    sent = await desk.say("Hello")
    async with desk.follow(sent["run_id"]) as events:
        await until(events, "tokens")
    waiting = await desk.say("Are you there?", sent["chat_id"])
    assert waiting["waits"]
    await asyncio.wait_for(desk.turns.close(), 10)

    restarted = Turns(desk.app.state.database, desk.models.secrets)
    await restarted.recover()
    await asyncio.wait_for(restarted.idle(), 20)

    chat = await desk.read(f"/chats/{sent['chat_id']}")
    assert [(each["author"], each["ended"]) for each in chat["messages"]] == [
        ("you", None),
        ("you", None),
        ("jess", "interrupted"),
        ("jess", "answer"),
    ]
    assert (chat["messages"][2]["text"], chat["messages"][3]["text"]) == ("Good m", "Here I am")
    # The model still knows what it was asked before
    assert "Hello" in "\n".join(words_of(each) for each in desk.asked()["messages"])


async def test_a_turn_that_cant_take_its_lease_leaves_the_chat_free_for_the_next(
    desk: ChatDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object) -> None:
        msg = "no connection"
        raise OSError(msg)

    with monkeypatch.context() as patched:
        patched.setattr("jess.chat.turns.hold", broken)
        chat = await desk.talk("Hello")
    assert (chat["replying"], chat["messages"][-1]["ended"]) == (None, "interrupted")

    desk.outside.answers = [says("Here I am")]
    chat = await desk.talk("Are you there?", chat["id"])
    assert chat["messages"][-1]["text"] == "Here I am"
    assert "Hello" in "\n".join(words_of(each) for each in desk.asked()["messages"])


async def test_a_long_chat_is_compacted_once_what_it_said_is_in_the_items(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path
) -> None:
    async with chat_desk(settings, database, user_id, tmp_path, context=4_000) as desk:
        item_id = await task(desk, "Kitchen tiles")
        desk.outside.answers = [says("Noted"), says("Noted too")]
        chat = await desk.talk("Green tiles. " + "They fit the light well. " * 260, item_ids=[str(item_id)])
        stable = words_of(desk.asked()["messages"][0])
        distilled = {"notes": [{"item_id": str(item_id), "note": "Green tiles"}], "tasks": [], "summary": "Chose green"}
        desk.outside.answers = [calls("final_result", **distilled), says("Green")]

        await desk.talk("Which color?", chat["id"])

        distill, turn = desk.asked(-2), desk.asked()
        assert (distill["model"], "They fit the light" in str(distill["messages"])) == (SMALL, True)
        said = "\n".join(words_of(each) for each in turn["messages"])
        assert "They fit the light" not in said
        assert "Chose green" in said
        assert words_of(turn["messages"][0]) == stable
        assert "Green tiles" in str(await desk.read(f"/items/{item_id}"))
        # What you see of the chat is whole
        assert "They fit the light" in (await desk.read(f"/chats/{chat['id']}"))["messages"][0]["text"]

        # What you write after it stays in what the model reads, or the next compaction would lose it
        desk.outside.answers = [says("Oak"), says("Yes")]
        await desk.talk("And the floor?", chat["id"])
        await desk.talk("Sure?", chat["id"])
        said = "\n".join(words_of(each) for each in desk.asked()["messages"])
        assert [each for each in ("Chose green", "Which color?", "And the floor?", "Sure?") if each not in said] == []


async def test_a_deleted_chat_takes_its_words_with_it_and_leaves_what_it_changed_and_cost(desk: ChatDesk) -> None:
    item_id = await task(desk, "Call the plumber")
    desk.outside.answers = [calls("items_change", item_id=str(item_id), title="Plumber"), says("Zanzibar done")]
    sent = await desk.say("Rename it from Marrakesh")
    await desk.replied()

    await desk.write("DELETE", f"/chats/{sent['chat_id']}")

    assert (await desk.api.get(f"/api/chats/{sent['chat_id']}")).status_code == 404
    kept = await rows(desk.work, "run_events", UUID(sent["run_id"]))
    assert {each["kind"] for each in kept} == {"status"}
    async with desk.work.transaction() as session:
        events = (await session.execute(text("SELECT coalesce(state::text, '') || output FROM runs"))).scalars().all()
    assert not [each for each in events if "Zanzibar" in each or "Marrakesh" in each]
    assert (await desk.read(f"/items/{item_id}"))["title"] == "Plumber"
    assert len(await desk.models.entries()) == 2


async def test_over_a_limit_the_turn_answers_and_says_so(desk: ChatDesk) -> None:
    await desk.models.limit("0.01")
    dear = event(usage={"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12, "cost": 0.02})
    desk.outside.answers = [Reply([words("Good morning", "stop"), dear, END[-1]])]

    chat = await desk.talk("Hello")

    reply = chat["messages"][-1]
    assert (reply["ended"], reply["text"]) == ("answer", "Good morning")
    assert float(reply["over_limit"]["amount"]) == pytest.approx(0.01)


async def test_what_a_turn_asks_your_yes_for_stays_with_its_chat(desk: ChatDesk) -> None:
    desk.outside.answers = [calls("settings_propose", planning_weeks=3), says("It waits for your yes")]
    chat = await desk.talk("Plan three weeks ahead")
    (card,) = chat["approvals"]
    listed = await desk.read("/chats")
    assert (card["state"], listed["chats"][0]["state"]) == ("open", "needs_yes")

    no = {"version": card["version"], "answer": {"template": "approve", "approved": False}}
    await desk.write("POST", f"/decisions/{card['id']}/answer", no)

    (card,) = (await desk.read(f"/chats/{chat['id']}"))["approvals"]
    listed = await desk.read("/chats")
    assert (card["state"], card["answer"]["approved"], listed["chats"][0]["state"]) == ("answered", False, None)


async def test_a_task_a_turn_planned_again_says_when_it_was_and_when_it_is(desk: ChatDesk) -> None:
    item_id = await task(desk, "Pricing page")
    chat = await desk.talk("Replan around it")
    times = [datetime(2026, 12, 17, hour, tzinfo=UTC) for hour in (10, 13)]
    was, now = (
        PlannedBlock(
            id=uuid7(),
            user_id=desk.models.user,
            item_id=item_id,
            kind="work",
            starts_at=at,
            ends_at=at + timedelta(hours=1),
        )
        for at in times
    )
    async with desk.work.transaction() as session:
        async with recording(session, ChangeSetRow(actor=Actor.YOU, summary="Planned it")):
            session.add(was)
        ids = select(Run.change_set_id).where(Run.chat_id == UUID(chat["id"]))
        turn = (await session.execute(ids)).scalar_one()
        assert turn is not None
        async with recording(session, ChangeSetRow(actor=Actor.JESS, summary="Planned the week", id=turn)):
            await session.delete(was)
            session.add(now)

    (changed,) = (await desk.read(f"/chats/{chat['id']}"))["changed"]
    assert (changed["title"], changed["kind"]) == ("Pricing page", "moved")
    assert (changed["was"], changed["now"]) == ("2026-12-17T10:00:00Z", "2026-12-17T13:00:00Z")


async def test_a_setup_guide_comes_with_the_step_you_are_at_and_its_last_test(desk: ChatDesk) -> None:
    guide = {"id": "openrouter", "name": "OpenRouter", "steps": ["Create a key", "Paste it"], "step": 1}
    chat = await desk.talk("Where?", guide=guide)
    await desk.write("PATCH", f"/chats/{chat['id']}", {"guide": guide | {"step": 2, "last_test": "Refused"}})
    await desk.talk("And now?", chat["id"])

    first, last = (words_of(desk.asked(n)["messages"][-1]) for n in (0, 1))
    assert '"step": 1' in first
    assert '"step": 2' in last
    assert '"last_test": "Refused"' in last
