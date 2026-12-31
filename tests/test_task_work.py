"""Jess works on its own tasks, and prepares yours (features §9, tech §1.8): what starts it, and what its end does."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.commands.briefing.wrap import done
from jess.commands.item_work.commands import StartWork
from jess.commands.items.change import ChangeItem
from jess.commands.items.common import Owner
from jess.commands.pauses import PauseSpace, ResumeSpace
from jess.commands.routines.kinds import NoSettings
from jess.commands.series.commands import OnSchedule, SetRepeat
from jess.commands.settings import ChangeSettings
from jess.db.database import Database
from jess.settings import JessSettings
from tests.chat_desk import ChatDesk
from tests.fake_openrouter import Reply, calls, says
from tests.series_desk import series_clock
from tests.task_desk import cards, do, ends, given, notes, pass_over, runs_on
from tests.test_chat_steering import WHICH, said
from tests.work_desk import answer, found, work, work_desk

FOUND = "1. The first\n2. The second\n3. The third"


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[ChatDesk]:
    async with work_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


async def test_a_task_given_to_jess_ends_done_with_its_result_and_undo_opens_it_again(desk: ChatDesk) -> None:
    project = await given(desk, "Redo the site", owner=Owner.YOU)
    where = (await desk.read(f"/items/{project}"))["space_id"]
    desk.outside.answers = [ends("done", FOUND)]
    item_id = await given(desk, "Find three examples", parent_id=project, space_id=where)
    assert await runs_on(desk, item_id) == ["running"]

    await work(desk)

    assert "Find three examples" in said(desk.asked())
    assert "Redo the site" in said(desk.asked())
    assert (await desk.read(f"/items/{item_id}"))["status"] == "done"
    assert await notes(desk, item_id) == [FOUND]
    async with desk.work.transaction() as session:
        (row,) = await done(session, NoSettings(), datetime.now(UTC))
    assert (row.text, row.note, row.asks) == ("Find three examples", "Done by me", None)
    await desk.write("POST", f"/activity/{row.undo}/undo")
    await work(desk)
    assert (await desk.read(f"/items/{item_id}"))["status"] == "not_started"
    # Taking it back isn't asking for it again
    assert await runs_on(desk, item_id) == ["deliver"]


@pytest.mark.parametrize("asks", [calls("ask_user", card=WHICH), ends("needs_you", "Two fit", question=WHICH)])
async def test_a_question_holds_no_worker_and_its_answer_goes_on_once(desk: ChatDesk, asks: Reply) -> None:
    desk.outside.answers = [asks]
    item_id = await given(desk, "Book the hall")
    await work(desk)
    assert await runs_on(desk, item_id) == ["needs_you"]
    desk.outside.answers = [ends("done", "Another")]
    other = await given(desk, "Find a caterer")
    await work(desk)
    assert (await desk.read(f"/items/{other}"))["status"] == "done"

    (card,) = await cards(desk)
    desk.outside.answers = [ends("done", "Friday it is")]
    await answer(desk, card, option="fri")
    await work(desk)
    await work(desk)

    assert await runs_on(desk, item_id) == ["needs_you", "deliver"]
    assert "Friday" in said(desk.asked())
    assert (await desk.read(f"/items/{item_id}"))["status"] == "done"


async def test_a_task_of_yours_stays_open_and_your_words_start_it_again(desk: ChatDesk) -> None:
    item_id = await given(desk, "Write the speech", owner=Owner.YOU)
    assert await runs_on(desk, item_id) == []
    ask = calls("task_work", item_id=str(item_id), do="A first draft", said="Prepare a draft")
    desk.outside.answers = [ask, says("Started."), ends("done", "Dear all")]
    chat = await desk.talk("Prepare a draft")
    await work(desk)
    task = await desk.read(f"/items/{item_id}")
    assert (task["status"], await notes(desk, item_id)) == ("not_started", ["Dear all"])

    wrong = calls("task_work", item_id=str(item_id), said="It is too stiff", not_right=True)
    desk.outside.answers = [wrong, says("On it."), ends("done", "Hi everyone")]
    await desk.talk("It is too stiff", chat["id"])
    await work(desk)

    assert "It is too stiff" in said(desk.asked())
    assert await notes(desk, item_id) == ["Dear all", "Hi everyone"]
    assert (await desk.read(f"/items/{item_id}"))["status"] == "not_started"
    corrected = await found(desk, "SELECT corrected FROM item_work ORDER BY id")
    assert corrected == [("It is too stiff",), (None,)]


async def test_three_runs_with_progress_and_no_end_are_followed_by_a_card(desk: ChatDesk) -> None:
    desk.outside.answers = [ends("progress", f"Part {n}") for n in range(1, 5)]
    item_id = await given(desk, "Map the market")
    for _ in range(3):
        await work(desk)
    assert await notes(desk, item_id) == ["Part 1", "Part 2", "Part 3"]
    (card,) = await cards(desk)
    assert card["payload"]["title"] == 'I couldn\'t finish "Map the market"'

    await answer(desk, card, option="mine")
    await work(desk)

    assert (await desk.read(f"/items/{item_id}"))["owner"] == "you"
    assert len(await runs_on(desk, item_id)) == 3


async def test_progress_that_repeats_itself_is_not_followed(desk: ChatDesk) -> None:
    desk.outside.answers = [ends("progress", "The same")] * 3
    item_id = await given(desk, "Map the market")
    for _ in range(2):
        await work(desk)
    assert (len(await runs_on(desk, item_id)), len(await cards(desk))) == (2, 1)


async def test_what_could_not_be_done_says_why_and_is_tried_again_from_its_card(desk: ChatDesk) -> None:
    desk.outside.answers = [ends("failed", "The first is closed", why="No shop answers")]
    item_id = await given(desk, "Find the part")
    await work(desk)
    (card,) = await cards(desk)
    assert (card["payload"]["line"], await notes(desk, item_id)) == ("No shop answers", ["The first is closed"])

    desk.outside.answers = [ends("done", "Found")]
    await answer(desk, card, option="again")
    await work(desk)
    assert (await desk.read(f"/items/{item_id}"))["status"] == "done"


async def test_a_wait_is_looked_at_again_on_its_day(desk: ChatDesk) -> None:
    wait = {"who": "The printer", "what": "A quote", "look_again": "2020-01-01"}
    desk.outside.answers = [ends("waiting", "Asked", wait=wait), ends("done", "The quote")]
    item_id = await given(desk, "Get a quote")
    await work(desk)
    task = await desk.read(f"/items/{item_id}")
    assert (task["status"], task["wait"]["who"], task["jess_at_work"]["held_by"]) == (
        "waiting",
        "The printer",
        "waiting",
    )
    async with desk.work.transaction() as session:
        await session.execute(text("UPDATE item_work SET looks_on = current_date - 1"))
    await work(desk)
    assert (await desk.read(f"/items/{item_id}"))["status"] == "done"


async def _cut(desk: ChatDesk) -> None:
    """Its worker is gone, and its lease with it."""
    async with desk.work.transaction() as session:
        await session.execute(text("UPDATE runs SET status = 'interrupted', finished_at = now()"))
        await session.execute(text("DELETE FROM procrastinate_jobs WHERE task_name = 'items.work'"))


async def test_a_run_cut_short_leaves_nothing_half_written_and_starts_again(desk: ChatDesk) -> None:
    gate = asyncio.Event()
    item_id = await given(desk, "Tidy the list")
    renaming = calls("items_change", item_id=str(item_id), title="Half done")
    then = ends("done", "Never said", gate=gate)
    desk.outside.answers = [renaming, then, ends("done", "Tidied")]
    working = asyncio.create_task(work(desk))
    await asyncio.wait_for(then.asked.wait(), 20)
    assert (await desk.read(f"/items/{item_id}"))["title"] == "Half done"
    async with desk.work.transaction() as session:
        await session.execute(text("UPDATE runs SET status = 'interrupted', finished_at = now()"))
    gate.set()
    await asyncio.wait_for(working, 20)
    await work(desk)

    assert (await desk.read(f"/items/{item_id}"))["title"] == "Tidy the list"
    assert await runs_on(desk, item_id) == ["interrupted", "deliver"]
    assert await notes(desk, item_id) == ["Tidied"]


async def test_a_run_cut_after_it_may_have_acted_outside_is_not_repeated(desk: ChatDesk) -> None:
    item_id = await given(desk, "Order the part")
    await _cut(desk)
    async with desk.work.transaction() as session:
        reached = (
            "INSERT INTO run_reached (id, user_id, run_id, at, host, method, result, status)"
            " SELECT uuidv7(), user_id, id, now(), 'shop.example', 'POST', 'reached', 200 FROM runs"
        )
        await session.execute(text(reached))
    await pass_over(desk)
    assert await runs_on(desk, item_id) == ["interrupted"]
    (card,) = await cards(desk)
    assert "outside Jess" in card["payload"]["line"]


async def test_a_pause_of_the_task_or_its_space_starts_no_run_and_its_end_does(desk: ChatDesk) -> None:
    item_id = await given(desk, "Sort the photos", jess_paused=True)
    assert await runs_on(desk, item_id) == []
    assert (await desk.read(f"/items/{item_id}"))["jess_at_work"]["held_by"] == "paused"
    where = UUID((await desk.read(f"/items/{item_id}"))["space_id"])
    await do(desk, PauseSpace(space_id=where))
    await do(desk, ChangeItem(item_id=item_id, jess_paused=False))
    assert await runs_on(desk, item_id) == []

    await do(desk, ResumeSpace(space_id=where))
    assert await runs_on(desk, item_id) == ["running"]
    # And one under way stops with it
    await do(desk, ChangeItem(item_id=item_id, jess_paused=True))
    await do(desk, ChangeItem(item_id=item_id, jess_paused=False))
    assert await runs_on(desk, item_id) == ["stopped", "running"]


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


async def test_not_right_on_a_repeating_task_starts_again_now_and_its_next_time_has_its_own_run(
    desk: ChatDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = series_clock(monkeypatch)
    await do(desk, ChangeSettings(home_time_zone="Europe/Paris"))
    weekly = OnSchedule(rule="FREQ=WEEKLY", starts_on=date(2027, 1, 4))
    item_id = await given(desk, "Sum up the week", owner=Owner.YOU)
    await do(desk, SetRepeat(item_id=item_id, repeat=weekly))
    await do(desk, ChangeItem(item_id=item_id, owner=Owner.JESS))
    desk.outside.answers = [ends("done", "Too long"), ends("done", "Short")]
    await work(desk)
    assert await runs_on(desk, item_id) == ["deliver"]
    times = "SELECT status FROM occurrences ORDER BY due_at LIMIT 2"
    assert await found(desk, times) == [("done",), ("open",)]

    await do(desk, StartWork(item_id=item_id, said="It is too long", not_right=True))
    await work(desk)
    await work(desk)

    assert await notes(desk, item_id) == ["Too long", "Short"]
    assert await runs_on(desk, item_id) == ["deliver", "deliver"]
    # The next one isn't taken for done
    assert await found(desk, times) == [("done",), ("open",)]
    clock.at += timedelta(days=7)
    await pass_over(desk)
    assert await runs_on(desk, item_id) == ["deliver", "deliver", "running"]


async def test_a_task_works_once_at_a_time_and_stops_when_it_is_taken_back(desk: ChatDesk) -> None:
    item_id = await given(desk, "Find a plumber")
    await do(desk, StartWork(item_id=item_id))
    assert await runs_on(desk, item_id) == ["stopped", "running"]
    await do(desk, ChangeItem(item_id=item_id, owner=Owner.YOU))
    assert await runs_on(desk, item_id) == ["stopped", "stopped"]
    assert (await desk.read(f"/items/{item_id}"))["jess_at_work"] is None
