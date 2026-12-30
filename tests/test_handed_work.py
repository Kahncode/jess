"""Long work a chat hands to the background (features §9b, tech §1.8): the chat stays free, and has the result once."""

import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.db.database import Database
from jess.settings import JessSettings
from tests.chat_desk import ChatDesk
from tests.fake_openrouter import calls, says
from tests.items import item, space
from tests.test_chat_steering import WHICH, said
from tests.work_desk import answer, found, from_jess, handed, reports, saying, work, work_desk

STARTED = ("answer", "Started. I report back here.")


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[ChatDesk]:
    async with work_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


async def state_of(desk: ChatDesk) -> tuple[str | None, str]:
    (listed_chat,) = (await desk.read("/chats"))["chats"]
    return listed_chat["state"], listed_chat["gist"]


async def test_the_chat_answers_while_the_work_goes_on_and_has_its_result_once(desk: ChatDesk) -> None:
    gate = asyncio.Event()
    table = "| Shop | A week |\n|---|---|\n| First | 260 |"
    at_it = saying(f"Reading the second shop\n\n{table}", "items_search", text="skis")
    last = reports("Take the second shop.", "### Shops\n\nThe second is cheaper", gate=gate)
    chat_id = await handed(desk, at_it, last, says("It is noon"), says("The second one"))

    working = asyncio.create_task(work(desk))
    await asyncio.wait_for(last.asked.wait(), 20)
    chat = await desk.read(f"/chats/{chat_id}")
    ((under_way,), made) = chat["work"], chat["made"]
    assert (under_way["state"], under_way["doing"], chat["replying"]) == ("working", "Reading the second shop", None)
    assert made == {"name": "The comparison", "text": table, "so_far": True}
    assert await state_of(desk) == ("working", "Reading the second shop")
    chat = await desk.talk("What time is it?", chat_id)
    assert chat["messages"][-1]["text"] == "It is noon"
    assert "Skis for two: at work" in said(desk.asked())

    gate.set()
    await asyncio.wait_for(working, 20)
    # As after a restart of the worker, and of the API
    await work(desk)
    await desk.turns.recover()

    chat = await desk.read(f"/chats/{chat_id}")
    assert from_jess(chat) == [STARTED, ("answer", "It is noon"), ("answer", "Take the second shop.")]
    took = chat["messages"][-1]["work"]
    assert (took["background"], [each["tool"] for each in took["tools"]]) == (True, ["items_search"])
    assert took["seconds"] > 0
    assert (chat["work"], chat["made"]["text"]) == ([], "### Shops\n\nThe second is cheaper")
    assert await state_of(desk) == ("reported_back", "Take the second shop.")
    await desk.talk("Which one?", chat_id)
    assert "Take the second shop." in said(desk.asked())
    assert "The second is cheaper" in said(desk.asked())


async def test_work_cut_with_its_process_is_told_as_cut_once(desk: ChatDesk) -> None:
    chat_id = await handed(desk)
    # Its worker is gone, and its lease with it
    async with desk.work.transaction() as session:
        cut = (
            "UPDATE runs SET lease_expires_at = clock_timestamp() - interval '1 second' WHERE works_for_id IS NOT NULL"
        )
        await session.execute(text(cut))

    await work(desk)

    chat = await desk.read(f"/chats/{chat_id}")
    assert (from_jess(chat), chat["work"]) == ([STARTED, ("interrupted", "")], [])


async def test_stop_ends_the_work_and_nothing_it_writes_after_is_taken(desk: ChatDesk) -> None:
    async with desk.work.transaction() as session:
        item_id = (await item(session, "Rent the skis", space_id=await space(session, "Home"))).id
    gate = asyncio.Event()
    renaming = calls("items_change", gate=gate, item_id=str(item_id), title="Renamed")
    chat_id = await handed(desk, renaming, reports("Renamed"))
    working = asyncio.create_task(work(desk))
    await asyncio.wait_for(renaming.asked.wait(), 20)
    ((work_id,),) = await found(desk, "SELECT id FROM handed_work")

    await desk.write("POST", f"/chats/{chat_id}/work/{work_id}/stop")
    gate.set()
    await asyncio.wait_for(working, 20)
    await desk.write("POST", f"/chats/{chat_id}/work/{work_id}/stop")

    chat = await desk.read(f"/chats/{chat_id}")
    assert (from_jess(chat), chat["work"]) == ([STARTED, ("stopped", "")], [])
    assert (await desk.read(f"/items/{item_id}"))["title"] == "Rent the skis"


async def test_a_question_is_answered_from_a_card_and_the_work_goes_on_once(desk: ChatDesk) -> None:
    chat_id = await handed(desk, calls("ask_user", card=WHICH), reports("Friday it is."))
    await work(desk)
    chat = await desk.read(f"/chats/{chat_id}")
    card = chat["work"][0]["question"]
    assert (chat["work"][0]["state"], card["payload"]["title"]) == ("waiting", "Which day?")
    assert (await state_of(desk))[0] == "question"
    inbox = await desk.read("/decisions")
    assert card["id"] in str(inbox)

    await answer(desk, card, option="fri")
    await work(desk)
    await work(desk)

    assert '"answer":"Friday"' in said(desk.asked()).replace(" ", "")
    chat = await desk.read(f"/chats/{chat_id}")
    assert (from_jess(chat), chat["work"]) == ([STARTED, ("answer", "Friday it is.")], [])
    # What it did before it asked is in the same reply
    assert [each["tool"] for each in chat["messages"][-1]["work"]["tools"]] == ["ask_user"]


async def test_stopped_at_its_question_the_work_never_goes_on(desk: ChatDesk) -> None:
    chat_id = await handed(desk, calls("ask_user", card=WHICH), reports("Friday it is."))
    await work(desk)
    ((under_way,),) = [(await desk.read(f"/chats/{chat_id}"))["work"]]
    await answer(desk, under_way["question"], option="fri")

    await desk.write("POST", f"/chats/{chat_id}/work/{under_way['id']}/stop")
    await work(desk)

    assert from_jess(await desk.read(f"/chats/{chat_id}")) == [STARTED, ("stopped", "")]


async def test_a_question_you_close_has_the_work_go_on_without_an_answer(desk: ChatDesk) -> None:
    chat_id = await handed(desk, calls("ask_user", card=WHICH), reports("Any day works."))
    await work(desk)
    ((under_way,),) = [(await desk.read(f"/chats/{chat_id}"))["work"]]
    card = under_way["question"]

    await desk.write("POST", f"/decisions/{card['id']}/dismiss", {"version": card["version"]})
    await work(desk)

    assert from_jess(await desk.read(f"/chats/{chat_id}")) == [STARTED, ("answer", "Any day works.")]


async def test_a_question_you_close_can_be_opened_again_while_undo_is_offered(
    desk: ChatDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("jess.chat.work_waiting.UNDO_FOR", timedelta(hours=1))
    chat_id = await handed(desk, calls("ask_user", card=WHICH), reports("Friday it is."))
    await work(desk)
    (under_way,) = (await desk.read(f"/chats/{chat_id}"))["work"]
    card = under_way["question"]

    closed = await desk.write("POST", f"/decisions/{card['id']}/dismiss", {"version": card["version"]})
    await work(desk)
    assert from_jess(await desk.read(f"/chats/{chat_id}")) == [STARTED]

    await desk.write("POST", f"/activity/{closed['change_set_id']}/undo", {})
    (under_way,) = (await desk.read(f"/chats/{chat_id}"))["work"]
    await answer(desk, under_way["question"], option="fri")
    await work(desk)
    assert from_jess(await desk.read(f"/chats/{chat_id}")) == [STARTED, ("answer", "Friday it is.")]


@pytest.mark.parametrize(
    ("given", "told"),
    [
        ({"approved": True}, "They said yes, and it is done."),
        ({"approved": False}, "They said no. Go on without it"),
        ({"approved": False, "reason": "Make it Lisbon"}, "what to do instead: Make it Lisbon"),
    ],
    ids=["yes", "no", "no, because"],
)
async def test_after_an_approval_the_work_goes_on_from_there(
    desk: ChatDesk, given: dict[str, object], told: str
) -> None:
    asks = calls("settings_propose", planning_weeks=3)
    chat_id = await handed(desk, asks, reports("Two shops. The weeks wait for you."), reports("All done."))
    await work(desk)
    chat = await desk.read(f"/chats/{chat_id}")
    (card,), (under_way,) = chat["approvals"], chat["work"]
    assert (under_way["state"], under_way["doing"]) == ("waiting", "Two shops. The weeks wait for you.")
    assert from_jess(chat) == [STARTED]
    assert (await state_of(desk))[0] == "needs_yes"

    await answer(desk, card, **given)
    await work(desk)
    await desk.replied()

    assert told in said(desk.asked())
    assert from_jess(await desk.read(f"/chats/{chat_id}")) == [STARTED, ("answer", "All done.")]


async def test_an_approval_raised_before_a_question_is_still_waited_for_once_that_is_answered(desk: ChatDesk) -> None:
    steps = calls("settings_propose", planning_weeks=3), calls("ask_user", card=WHICH)
    chat_id = await handed(desk, *steps, reports("Friday. The weeks wait for you."), reports("All done."))
    await work(desk)
    (under_way,) = (await desk.read(f"/chats/{chat_id}"))["work"]

    await answer(desk, under_way["question"], option="fri")
    await work(desk)
    chat = await desk.read(f"/chats/{chat_id}")
    assert (from_jess(chat), [each["state"] for each in chat["work"]]) == ([STARTED], ["waiting"])

    await answer(desk, chat["approvals"][0], approved=True)
    await work(desk)
    assert "They said yes, and it is done." in said(desk.asked())
    chat = await desk.read(f"/chats/{chat_id}")
    assert (from_jess(chat), chat["work"]) == ([STARTED, ("answer", "All done.")], [])


async def test_at_a_limit_the_work_stops_and_the_chat_says_so(desk: ChatDesk) -> None:
    dear = saying("Reading the first shop", "items_search", text="skis", cost=6)
    chat_id = await handed(desk, dear, reports("Never said"))
    await desk.models.limit("5")

    await work(desk)

    last = (await desk.read(f"/chats/{chat_id}"))["messages"][-1]
    assert (last["ended"], last["reason"]["code"], last["text"]) == ("failed", "over_limit", "")
    assert last["over_limit"] is not None
