"""Routines made of parts (features §10, tech §3.13): what a run of one shows, and when it is next."""

import json
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.runs.parking import go_on_rested
from jess.db.database import Database
from jess.jobs import defer
from jess.settings import JessSettings
from jess.tools.executor import call_tool
from tests.agent_run import agent_run
from tests.conftest import write_headers
from tests.fake_openrouter import calls
from tests.outside_desk import unmarked_in
from tests.routine_desk import BROKEN, EMPTY, GREETING, MAIL, RoutineDesk, built_in, own, routine, routine_desk
from tests.test_chat_steering import WHICH


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[RoutineDesk]:
    async with routine_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


def states(run: dict[str, Any]) -> list[tuple[str, str]]:
    return [(each["name"], each["state"]) for each in run["parts"]]


async def test_a_routine_shows_what_its_parts_gave_and_keeps_it(desk: RoutineDesk) -> None:
    words = "Tell me what waits since last week"
    parts = [built_in(GREETING, says="Hello"), built_in(BROKEN), built_in(EMPTY), own("Waiting", words)]
    made = await desk.add(*parts)
    assert not made["is_on"]
    assert await desk.wake(made) is None

    # Your part's run was queued first
    desk.chats.outside.answers = [
        calls("final_result", text="Nothing waits"),
        calls("final_result", lines=["A quiet day"]),
    ]
    run = await desk.run(made)

    shown = [("A greeting", "shown"), ("Broken", "failed"), ("Empty", "nothing"), ("Waiting", "shown")]
    assert states(run) == shown
    assert (run["lines"], run["parts"][0]["rows"][0]["text"]) == (["A quiet day"], "Hello")
    assert run["parts"][3]["text"] == "Nothing waits"
    asked = "\n".join(call.content.decode() for call in desk.chats.outside.calls)
    assert words in asked
    # It goes on by itself from the first run that worked
    assert (await desk.chats.read(f"/routines/{made['id']}"))["is_on"]
    assert await desk.wake(made) is not None

    # On, it is a check-in: you are told once it has something to show, not of the try
    assert await desk.chats.read("/notifications") == []
    desk.chats.outside.answers = [calls("final_result", text="Nothing"), calls("final_result", lines=["Quiet"])]
    await desk.run(made)
    (told,) = await desk.chats.read("/notifications")
    assert (told["kind"], told["title"], told["reason"]) == ("check_in", "Morning", "no_device")

    await desk.chats.write("DELETE", f"/routines/{made['id']}")
    assert await desk.wake(made) is None
    assert await desk.chats.read(f"/routines/runs/{run['run_id']}") == run


@pytest.mark.parametrize("without", ["an answer", "money"])
async def test_without_a_model_the_rows_are_there(desk: RoutineDesk, without: str) -> None:
    if without == "money":
        await desk.chats.models.limit("0")
    else:
        desk.chats.outside.answer = 400
    run = await desk.run(await desk.add(built_in(GREETING), own("Waiting", "What waits?")))

    assert states(run) == [("A greeting", "shown"), ("Waiting", "failed")]
    assert ([each["text"] for each in run["parts"][0]["rows"]], run["lines"]) == (["Good morning"], None)
    assert run["parts"][1]["problem"]


async def test_rows_of_someone_elses_words_are_marked_for_the_model(desk: RoutineDesk) -> None:
    desk.chats.outside.answers = [calls("final_result", orders=[]), calls("final_result", lines=["Mail waits"])]
    run = await desk.run(await desk.add(built_in(MAIL)))

    worded = desk.chats.outside.calls[-1]
    assert run["lines"] == ["Mail waits"]
    assert "An email about the move" in worded.content.decode()
    assert "An email about the move" not in unmarked_in([worded])
    assert "Two to answer" in unmarked_in([worded])


async def test_a_part_that_asks_you_goes_on_from_your_answer(
    desk: RoutineDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("jess.commands.runs.questions.UNDO_FOR", timedelta(0))
    desk.chats.outside.answers = [calls("ask_user", card=WHICH), calls("final_result", text="Friday it is")]
    made = await desk.add(own("Plan the run", "When do I run?"))
    asked = await desk.run(made)
    (card,) = (await desk.chats.read("/decisions"))["no_rush"]
    assert (states(asked), asked["parts"][0]["decision_id"]) == ([("Plan the run", "waiting")], card["id"])

    await desk.answer({"template": "choose", "option": "fri"})
    await desk.work()

    (run,) = await desk.shown(made)
    assert (states(run), run["parts"][0]["text"]) == ([("Plan the run", "shown")], "Friday it is")


async def test_a_part_whose_models_rest_holds_those_after_it_until_one_is_back(desk: RoutineDesk) -> None:
    desk.chats.outside.answers = [503, calls("final_result", text="Two calls"), calls("final_result", text="Go out")]
    made = await desk.add(own("Waiting", "What waits?"), own("After", "And then?"))
    assert states(await desk.run(made)) == [("Waiting", "working"), ("After", "working")]
    assert len(desk.chats.outside.calls) == 1

    await desk.chats.models.back()
    (part,) = await desk.rows("SELECT part_run_id FROM routine_run_parts WHERE part_run_id IS NOT NULL")
    async with desk.chats.work.transaction() as session:
        await defer(session, go_on_rested, run_id=str(part["part_run_id"]))
    await desk.work()

    (run,) = await desk.shown(made)
    assert states(run) == [("Waiting", "shown"), ("After", "shown")]


async def test_undo_brings_back_a_part_with_its_words_and_its_place(desk: RoutineDesk) -> None:
    made = await desk.add(built_in(GREETING), own("Money", "What did I spend?\nBy week"), built_in(EMPTY))
    first, _, last = made["parts"]
    changed = await desk.change(made, parts=[{key: each[key] for key in ("id", "part")} for each in (last, first)])
    assert [each["name"] for each in changed["value"]["parts"]] == ["Empty", "A greeting"]

    await desk.undo(changed)

    assert await desk.chats.read(f"/routines/{made['id']}") == made


@pytest.mark.parametrize(
    ("parts", "error"),
    [
        ([{"part": {"type": "built_in", "kind": "tests.unknown"}}], "unknown_part"),
        ([built_in(EMPTY, says="Hello")], "part_settings"),
    ],
)
async def test_a_part_that_couldnt_run_is_refused(desk: RoutineDesk, parts: list[dict[str, Any]], error: str) -> None:
    answer = await desk.chats.api.post("/api/routines", json=routine(*parts), headers=write_headers())
    assert answer.json()["error"] == error
    assert await desk.chats.read("/routines") == []


@pytest.mark.parametrize("moved", [False, True])
async def test_a_routine_with_every_part_off_doesnt_run(desk: RoutineDesk, moved: bool) -> None:  # noqa: FBT001
    made = await desk.add(built_in(EMPTY))
    run_now = f"/automations/routines/{made['runs_as']}/run-now"
    await desk.run(made)
    due = await desk.wake(made)
    assert due is not None
    if moved:
        due += timedelta(hours=1)
        await desk.chats.write("POST", f"/automations/routines/{made['runs_as']}/move-next", {"to": due.isoformat()})
        assert await desk.wake(made) == due

    off = [{**each, "is_on": False} for each in [{key: made["parts"][0][key] for key in ("id", "part")}]]
    changed = await desk.change(made, parts=off)
    assert await desk.wake(made) is None
    assert (await desk.chats.write("POST", run_now, status=409))["error"] == "nothing_in_it"

    # Undo turns the part on again, and the routine is next when it was
    await desk.undo(changed)
    assert await desk.wake(made) == due


async def test_a_try_of_a_part_shows_what_it_gives_and_changes_nothing(desk: RoutineDesk) -> None:
    async def changes() -> list[dict[str, Any]]:
        return await desk.rows("SELECT id FROM change_sets")

    before = await changes()
    words = "Ask me how the week felt.\nOne question at a time."
    # What it tries to change is refused: it has no such tool
    desk.chats.outside.answers = [
        calls("items_create", title="Rest more"),
        calls("final_result", text="How did the week feel?"),
    ]
    part = {"type": "own", "name": "Check-in", "words": words, "kept_on": None}
    tried = await desk.chats.write("POST", "/routines/parts/try", part)
    assert tried["state"] == "working"
    await desk.work()

    now = await desk.chats.read(f"/routines/parts/tries/{tried['run_id']}")
    assert (now["state"], now["text"]) == ("shown", "How did the week feel?")
    assert json.dumps(words)[1:-1] in desk.chats.outside.calls[0].content.decode()
    assert await changes() == before
    assert await desk.rows("SELECT id FROM items") == []
    assert await desk.chats.read("/routines") == []


FOLLOWS = {"kind": "follows_hours", "follows": "first_window"}


async def test_changing_your_windows_moves_the_next_run_but_not_that_of_a_set_time(desk: RoutineDesk) -> None:
    def window(starts: str) -> dict[str, Any]:
        week = [{"day": day, "starts": starts, "ends": "18:00:00"} for day in range(7)]
        return {"name": "Work", "zone_mode": "follows_me", "work": True, "hours": {"weekly": week, "dates": []}}

    async def times() -> tuple[str | None, str | None]:
        follows_at, stays_at = await desk.wake(follows), await desk.wake(stays)
        return follows_at and f"{follows_at:%H:%M}", stays_at and f"{stays_at:%H:%M}"

    path = f"/windows/{(await desk.chats.write('POST', '/windows', window('09:00:00')))['value']['id']}"
    follows, stays = await desk.add(built_in(EMPTY), schedule=FOLLOWS), await desk.add(built_in(EMPTY))
    for each in (follows, stays):
        await desk.run(each)
    assert await times() == ("09:00", "08:00")

    changed = await desk.chats.write("PUT", path, window("06:40:00"))
    assert await times() == ("06:40", "08:00")
    await desk.undo(changed)
    assert await times() == ("09:00", "08:00")
    # No window left: no day has a first one
    await desk.chats.write("DELETE", path)
    assert await times() == (None, "08:00")


async def test_saying_a_window_is_for_work_moves_the_wrap_to_its_end_and_nothing_else(desk: RoutineDesk) -> None:
    def window(name: str, ends: str, *, work: bool = False) -> dict[str, Any]:
        week = [{"day": day, "starts": "09:00:00", "ends": ends} for day in range(7)]
        return {"name": name, "zone_mode": "follows_me", "work": work, "hours": {"weekly": week, "dates": []}}

    async def wrap_at() -> str:
        due_at = await desk.wake(wrap)
        assert due_at is not None
        return f"{due_at:%H:%M}"

    office = (await desk.chats.write("POST", "/windows", window("Office", "17:00:00")))["value"]
    await desk.chats.write("POST", "/windows", window("Evening", "22:00:00"))
    await desk.chats.write("PATCH", "/settings", {"home_time_zone": "UTC"})
    space = (await desk.chats.write("POST", "/spaces", {"name": "Work"}))["value"]["id"]
    item = {"title": "Call the bank", "space_id": space}
    task = (await desk.chats.write("POST", "/items", item))["value"]["id"]
    period = "starts_at=2027-01-04T00:00:00Z&ends_at=2027-01-11T00:00:00Z"
    can_happen = f"/items/{task}/can-happen?{period}"
    wrap = await desk.add(built_in(EMPTY), schedule={"kind": "follows_hours", "follows": "work_end"})
    await desk.run(wrap)
    windows, before = await desk.chats.read("/windows"), await desk.chats.read(can_happen)
    assert (await wrap_at(), len(before["ranges"])) == ("22:00", 7)

    changed = await desk.chats.write("PUT", f"/windows/{office['id']}", window("Office", "17:00:00", work=True))

    assert await wrap_at() == "17:00"
    assert await desk.chats.read(can_happen) == before
    await desk.undo(changed)
    assert (await wrap_at(), await desk.chats.read("/windows")) == ("22:00", windows)


async def test_a_new_time_moves_the_next_run(desk: RoutineDesk) -> None:
    made = await desk.add(built_in(EMPTY))
    await desk.run(made)

    await desk.change(made, schedule={"kind": "at_time", "at": "05:15:00", "days": [2]})

    moved = await desk.wake(made)
    assert moved is not None
    assert (moved.weekday(), f"{moved:%H:%M}") == (2, "05:15")


YES = {"template": "approve", "approved": True}


async def test_in_a_chat_jess_asks_to_change_a_routine_and_your_yes_does_it(desk: RoutineDesk) -> None:
    made = await desk.add(built_in(GREETING))
    words = " ".join(f"Look at bill number {number}." for number in range(30))
    kept = [{"id": made["parts"][0]["id"], **built_in(GREETING)}]
    wanted = routine(*kept, own("Bills", words), schedule={"kind": "at_time", "at": "10:00:00", "days": [5]})
    async with agent_run(desk.chats.work, desk.chats.models.secrets) as held:
        asked = await call_tool(held, "routines_propose", {"routine_id": made["id"], "routine": wanted})
        assert asked.status == "done", asked.content
    assert await desk.chats.read(f"/routines/{made['id']}") == made

    (card,) = await desk.rows("SELECT payload FROM decisions")
    # What the part will do is all on the card
    assert words in " ".join(each["value"] for each in card["payload"]["facts"])
    await desk.answer(YES)

    now = await desk.chats.read(f"/routines/{made['id']}")
    assert ([each["name"] for each in now["parts"]], now["schedule"]["at"]) == (["A greeting", "Bills"], "10:00:00")


@pytest.mark.parametrize(
    ("part", "error"),
    [
        ({"part": {"type": "built_in", "kind": "tests.unknown"}}, "unknown_part"),
        (own("Check-in", "Ask me", "journal/None.md"), "page_not_found"),
    ],
)
async def test_jess_is_told_of_a_routine_that_couldnt_be_made_and_you_get_no_card(
    desk: RoutineDesk, part: dict[str, Any], error: str
) -> None:
    async with agent_run(desk.chats.work, desk.chats.models.secrets) as held:
        asked = await call_tool(held, "routines_propose", {"routine_id": None, "routine": routine(part)})

    assert (asked.status, asked.content["error"]) == ("refused", error)
    assert await desk.rows("SELECT id FROM decisions") == []


async def test_a_yes_to_a_routine_that_changed_since_changes_nothing(desk: RoutineDesk) -> None:
    made = await desk.add(built_in(GREETING))
    async with agent_run(desk.chats.work, desk.chats.models.secrets) as held:
        await call_tool(held, "routines_propose", {"routine_id": made["id"], "routine": routine()})
    changed = await desk.change(made, name="Evening")

    assert (await desk.answer(YES, 409))["error"] == "changed_since_asked"
    assert await desk.chats.read(f"/routines/{made['id']}") == changed["value"]
