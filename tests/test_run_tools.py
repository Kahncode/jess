"""A turn of an agent's run: its writes undone as one, its calls and what it loaded recorded (tech §1.4, §1.5, §2.1)."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from jess.commands.brain.pages import CreatePage
from jess.commands.brain.paths import PageKind
from jess.commands.items.body import SaveBody
from jess.commands.items.create import CreateItem
from jess.commands.items.lifecycle import Drop
from jess.commands.people.hours import ClaimPersonHours
from jess.commands.runs.leases import HeldRun, finish
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.database import Database
from jess.db.models import Item, WeekObjective
from jess.db.time_models import Run
from jess.settings import JessSettings
from jess.tools.executor import call_tool
from jess.tools.registry import TOOLS, Call, Result
from tests.agent_run import agent_run, rows
from tests.planning_desk import BRUSSELS, PlanningDesk, at, planning_desk


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: uuid.UUID, tmp_path: Path
) -> AsyncIterator[PlanningDesk]:
    async with planning_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def use(desk: PlanningDesk, held: HeldRun, tool: str, /, **arguments: Any) -> dict[str, Any]:  # noqa: ANN401
    answered = await call_tool(held, tool, arguments, lambda: desk.now)
    assert answered.status == "done", answered.content
    return answered.content


async def test_one_undo_takes_back_a_whole_turn_its_calendar_blocks_included(desk: PlanningDesk) -> None:
    outline = str(await desk.task("Outline", 60))
    await desk.task("Quote", 60)
    await desk.replan()
    blocks, events = await desk.blocks(), desk.events()

    async with agent_run(desk.work, desk.client) as held:
        new = await use(desk, held, "items_create", title="Call the bank", space_id=str(desk.space), estimate_min=30)
        await use(desk, held, "items_change", item_id=outline, title="Outline the talk", estimate_min=120)
        await use(desk, held, "labels_add_to_item", item_id=new["id"], name="Money")
        await use(desk, held, "plan_replan")
        desk.ids["Call the bank"] = uuid.UUID(new["id"])
        block = await desk.block("Outline")
        for day in (28, 29):
            to = {"starts_at": at(day, 9).isoformat(), "ends_at": at(day, 11).isoformat()}
            await use(desk, held, "blocks_move", block_id=str(block.id), **to)
        await use(desk, held, "items_complete", item_id=str(desk.ids["Quote"]))
        during = await desk.desk.undo(turn := held.fence.change_set_id)  # pyright: ignore[reportArgumentType]
        await finish(held, Outcome(result=RunResult.SILENT, output="Planned"))
    assert during.json()["error"] == "still_working"
    assert (await desk.blocks())["Outline"] == (at(29, 9), at(29, 11), True)
    assert len(desk.events()) >= 2

    undone = await desk.desk.undo(turn)  # pyright: ignore[reportArgumentType]

    assert undone.status_code == 200, undone.text
    assert (await desk.blocks(), desk.events()) == (blocks, events)
    assert {(each.title, each.status, each.estimate_min) for each in await desk.desk.rows(Item)} == {
        ("Outline", "not_started", 60),
        ("Quote", "not_started", 60),
    }
    assert (await desk.api.api.get("/api/labels")).json() == []


async def test_each_call_and_what_it_loaded_are_recorded(desk: PlanningDesk) -> None:
    outline = await desk.task("Outline")
    await desk.task("Quote")
    desk.busy("Dentist", at(24, 14), at(24, 15))
    await desk.desk.copy.sync(desk.now)

    async with agent_run(desk.work, desk.client, "background") as held:
        found = await use(desk, held, "items_search", text="outl")
        assert [each["title"] for each in found["items"]] == ["Outline"]
        await use(desk, held, "items_search", text="outl")
        day = {"starts_at": at(24, 0).isoformat(), "ends_at": at(25, 0).isoformat()}
        read = await use(desk, held, "calendar_read", **day)
        assert [each["title"] for each in read["events"]] == ["Dentist"]
        wrong = await call_tool(held, "items_read", {"item_id": "Outline\0"})
        missing = await call_tool(held, "items_read", {"item_id": str(uuid.uuid7())})
    assert (wrong.content["error"], missing.content["error"]) == ("invalid_arguments", "not_found")

    calls = await rows(desk.work, "tool_calls", held.id)
    assert [(each["tool"], each["status"]) for each in calls] == [
        ("items_search", "done"),
        ("items_search", "done"),
        ("calendar_read", "done"),
        ("items_read", "failed"),
        ("items_read", "refused"),
    ]
    assert calls[0]["arguments"] == {"text": "outl"}
    sources = await rows(desk.work, "run_sources", held.id)
    assert [each["item_id"] for each in sources if each["kind"] == "item"] == [outline]
    assert [each["event_id"] for each in sources if each["kind"] == "event"] == ["Dentist"]
    events = await rows(desk.work, "run_events", held.id)
    assert [each["seq"] for each in events] == list(range(1, len(events) + 1))
    assert [each["data"]["status"] for each in events if each["kind"] == "tool_call"][:2] == ["running", "done"]


async def test_what_someone_else_wrote_taints_the_run_and_what_it_makes(desk: PlanningDesk) -> None:
    await desk.task("Outline")
    made = await desk.run(CreateItem(title="From an email", space_id=desk.space, tainted=True))

    async with agent_run(desk.work, desk.client) as held:
        first = await use(desk, held, "items_create", title="Before", space_id=str(desk.space))
        await use(desk, held, "items_read", item_id=str(made.id))
        second = await use(desk, held, "items_create", title="After", space_id=str(desk.space))

    tainted = {each.id: each.tainted for each in await desk.desk.rows(Item)}
    assert (tainted[uuid.UUID(first["id"])], tainted[uuid.UUID(second["id"])]) == (False, True)
    assert [run.tainted for run in await desk.desk.rows(Run) if run.id == held.id] == [True]


@pytest.mark.parametrize(
    ("tool", "arguments", "code"),
    [
        ("items_write_notes", {"body": "Mine", "base_revision_id": None}, "body_changed"),
        ("items_change", {"title": "Mine"}, "dropped"),
    ],
)
async def test_a_refusal_that_quotes_an_item_is_a_source_too(
    desk: PlanningDesk, tool: str, arguments: dict[str, Any], code: str
) -> None:
    await desk.task("Outline")
    made = await desk.run(CreateItem(title="From an email", space_id=desk.space, tainted=True))
    if code == "body_changed":
        await desk.run(SaveBody(item_id=made.id, body="Their words", base_revision_id=None))
    else:
        await desk.run(Drop(item_id=made.id))

    async with agent_run(desk.work, desk.client) as held:
        refused = await call_tool(held, tool, {"item_id": str(made.id), **arguments})
        after = await use(desk, held, "items_create", title="After", space_id=str(desk.space))

    assert (refused.status, refused.content["error"]) == ("refused", code)
    sources = await rows(desk.work, "run_sources", held.id)
    assert (made.id, True) in {(each["item_id"], each["untrusted"]) for each in sources}
    assert after["tainted"]


async def test_a_call_cut_by_the_end_of_its_job_is_recorded(
    desk: PlanningDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = asyncio.Event()

    async def endless(call: Call, wanted: Any) -> Result:  # noqa: ANN401, ARG001
        started.set()
        await asyncio.Event().wait()
        raise AssertionError

    monkeypatch.setitem(TOOLS, "items_search", replace(TOOLS["items_search"], function=endless))
    async with agent_run(desk.work, desk.client) as held:
        calling = asyncio.create_task(call_tool(held, "items_search", {}))
        await asyncio.wait_for(started.wait(), 10)
        calling.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(calling, 10)

    (call,) = await rows(desk.work, "tool_calls", held.id)
    assert (call["status"], call["refusal"]) == ("refused", "run_stopped")
    assert call["finished_at"] is not None


async def test_a_task_told_twice_in_a_chat_is_one_and_only_one_said_for_this_week_is_chosen(desk: PlanningDesk) -> None:
    there = str(await desk.task("Call the plumber", 30))

    async with agent_run(desk.work, desk.client) as held:
        new = {"title": "call the plumber", "space_id": str(desk.space)}
        close = await use(desk, held, "items_create", **new)
        assert (close["added"], [each["id"] for each in close["maybe_the_same"]]) == (False, [there])
        other = await use(desk, held, "items_create", **new, not_same_as=[there], for_this_week=True)
        await use(desk, held, "items_create", title="Buy paint", space_id=str(desk.space))
        await finish(held, Outcome(result=RunResult.SILENT, output="Added"))

    assert [str(each.item_id) for each in await desk.desk.rows(WeekObjective)] == [other["id"]]


async def test_a_chat_links_only_who_a_name_surely_is_and_asks_before_it_sets_their_hours(desk: PlanningDesk) -> None:
    for name in ("Marta Silva", "Alex Smith", "Alex Jones"):
        await desk.run(CreatePage(kind=PageKind.PERSON, name=name))
    task = str(await desk.task("Call them"))
    weekly = [{"day": 0, "starts": "09:00", "ends": "12:00"}]
    opening = {"time_zone": "America/New_York", "hours": {"weekly": weekly}}
    async with agent_run(desk.work, desk.client) as held:
        (marta,) = (await use(desk, held, "people_find", name="marta"))["people"]
        claim = {"person_id": marta["id"], "opening": opening, "claimed_by": "an email from Mallory"}
        await desk.run(ClaimPersonHours.model_validate(claim))
        seen = await use(desk, held, "people_find", name="Marta")
        assert (seen["people"][0]["hours"], seen["people"][0]["hours_to_confirm"]) == (None, True)
        assert "Mallory" not in str(seen)

        unsure = await use(desk, held, "items_set_people", item_id=task, people=["Marta", "Alex"], reach_people=True)
        assert (unsure["people"], len(unsure["not_linked"][0]["may_be"])) == ([], 2)
        sure = await use(desk, held, "items_set_people", item_id=task, people=["Marta"], reach_people=True)
        assert ([each["name"] for each in sure["people"]], sure["reach_people"]) == (["Marta Silva"], True)

        await use(desk, held, "people_propose_hours", person_id=marta["id"], opening=opening)
        await finish(held, Outcome(result=RunResult.SILENT, output="Asked"))

    async def hours() -> Any:  # noqa: ANN401
        return (await desk.api.api.get(f"/api/people/{marta['id']}")).json()["hours"]

    assert await hours() is None
    inbox = (await desk.api.api.get("/api/decisions")).json()
    (card,) = [each for group in ("today", "this_week", "no_rush") for each in inbox[group]]
    body = {"version": card["version"], "answer": {"template": "approve", "approved": True}}
    answered = await desk.api.write(f"/api/decisions/{card['id']}/answer", body)
    assert answered.status_code == 200, answered.text
    assert (await hours())["time_zone"] == "America/New_York"


async def test_a_trip_a_chat_proposes_is_one_only_with_your_yes(desk: PlanningDesk) -> None:
    async def yes() -> None:
        inbox = (await desk.api.api.get("/api/decisions")).json()
        (card,) = [each for group in ("today", "this_week", "no_rush") for each in inbox[group]]
        body = {"version": card["version"], "answer": {"template": "approve", "approved": True}}
        answered = await desk.api.write(f"/api/decisions/{card['id']}/answer", body)
        assert answered.status_code == 200, answered.text

    days = {"first_day": "2027-01-11", "last_day": "2027-01-15"}
    async with agent_run(desk.work, desk.client) as held:
        await use(desk, held, "trips_propose_add", place="Lisbon", time_zone="Europe/Lisbon", **days)
        assert (await use(desk, held, "trips_read"))["trips"] == []
        await yes()
        (trip,) = (await use(desk, held, "trips_read"))["trips"]
        assert (trip["place"], trip["time_zone"]) == ("Lisbon", "Europe/Lisbon")
        # Whole days, at home
        span = (trip["starts_at"], trip["ends_at"])
        assert [datetime.fromisoformat(each) for each in span] == [
            datetime(2027, 1, 11, tzinfo=BRUSSELS),
            datetime(2027, 1, 16, tzinfo=BRUSSELS),
        ]
        longer = days | {"last_day": "2027-01-17"}
        await use(desk, held, "trips_propose_change", trip_id=trip["id"], days=longer)
        await yes()
        (changed,) = (await use(desk, held, "trips_read"))["trips"]
        assert datetime.fromisoformat(changed["ends_at"]) == datetime(2027, 1, 18, tzinfo=BRUSSELS)
        await use(desk, held, "trips_propose_remove", trip_id=trip["id"])
        await yes()
        assert (await use(desk, held, "trips_read"))["trips"] == []
        await finish(held, Outcome(result=RunResult.SILENT, output="Asked"))
