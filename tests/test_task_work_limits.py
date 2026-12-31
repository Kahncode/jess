"""Jess's work on a task at a spending limit: it stops, says so, and goes on from where it was (features §9)."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest

from jess.db.database import Database
from jess.settings import JessSettings
from tests.chat_desk import ChatDesk
from tests.fake_openrouter import calls
from tests.task_desk import cards, ends, given, pass_over, runs_on
from tests.test_chat_steering import WHICH, said
from tests.work_desk import answer, work, work_desk


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[ChatDesk]:
    async with work_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


async def test_at_a_limit_no_run_starts_and_the_task_says_so(desk: ChatDesk) -> None:
    await desk.write("PUT", "/costs/limits", {"target": {}, "amount": "0"})
    item_id = await given(desk, "Find a plumber")
    assert await runs_on(desk, item_id) == []
    assert (await desk.read(f"/items/{item_id}"))["jess_at_work"]["held_by"] == "limit"
    await desk.write("PUT", "/costs/limits", {"target": {}, "amount": "20"})
    await pass_over(desk)
    assert await runs_on(desk, item_id) == ["running"]


@pytest.mark.parametrize("in_the_middle", [False, True])
async def test_an_answer_outlasts_the_limit_that_stops_the_run_it_started(
    desk: ChatDesk, *, in_the_middle: bool
) -> None:
    desk.outside.answers = [ends("needs_you", "Two fit", question=WHICH)]
    item_id = await given(desk, "Book the hall")
    await work(desk)
    (card,) = await cards(desk)
    # Room for no call, though the limit isn't used up: the run starts, and is stopped
    no_room = {"target": {}, "amount": "0.01"}
    gate = asyncio.Event()
    searches = calls("items_search", gate=gate, text="The big hall")
    desk.outside.answers = [searches]
    await answer(desk, card, option="fri")
    if in_the_middle:
        working = asyncio.create_task(work(desk))
        await asyncio.wait_for(searches.asked.wait(), 20)
        await desk.write("PUT", "/costs/limits", no_room)
        gate.set()
        await asyncio.wait_for(working, 20)
    else:
        await desk.write("PUT", "/costs/limits", no_room)
        await work(desk)
    assert await runs_on(desk, item_id) == ["needs_you", "silent"]
    assert (await desk.read(f"/items/{item_id}"))["jess_at_work"]["held_by"] == "limit"

    await desk.write("PUT", "/costs/limits", {"target": {}, "amount": "20"})
    desk.outside.answers = [ends("done", "Friday it is")]
    await work(desk)

    assert "Friday" in said(desk.asked())
    assert ("The big hall" in str(desk.asked())) is in_the_middle
    assert (await desk.read(f"/items/{item_id}"))["status"] == "done"


async def test_a_first_run_stopped_at_a_limit_goes_on_from_what_it_did(desk: ChatDesk) -> None:
    gate = asyncio.Event()
    item_id = await given(desk, "Order the part")
    searches = calls("items_search", gate=gate, text="The big shop")
    desk.outside.answers = [searches]
    working = asyncio.create_task(work(desk))
    await asyncio.wait_for(searches.asked.wait(), 20)
    await desk.write("PUT", "/costs/limits", {"target": {}, "amount": "0.01"})
    gate.set()
    await asyncio.wait_for(working, 20)
    assert await runs_on(desk, item_id) == ["silent"]

    await desk.write("PUT", "/costs/limits", {"target": {}, "amount": "20"})
    desk.outside.answers = [ends("done", "Ordered")]
    await work(desk)

    # The call, and what it gave
    assert [each["role"] for each in desk.asked()["messages"]][-3:] == ["assistant", "tool", "user"]
    assert "The big shop" in str(desk.asked())
    assert await runs_on(desk, item_id) == ["silent", "deliver"]
