"""The weekly review (features §10, §11, D125): what it finds, what you settle in it, and its card."""

from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.items.common import Preset
from jess.commands.items.lifecycle import Complete
from jess.commands.objectives.commands import ChooseForWeek
from jess.db.database import Database
from jess.settings import JessSettings
from jess.tools.executor import call_tool
from tests.agent_run import agent_run
from tests.conftest import write_headers
from tests.fake_calendar import ME
from tests.planning_desk import at, planning_desk
from tests.review_desk import NEXT_WEEK, THIS_WEEK, ReviewDesk

FRIDAY = at(25, 16)


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[ReviewDesk]:
    async with planning_desk(settings, database, user_id, tmp_path) as plan:
        yield await ReviewDesk.set_up(plan, monkeypatch)


def titles(found: list[dict[str, Any]]) -> list[str]:
    return [each["item"]["title"] for each in found]


async def choose(desk: ReviewDesk, *names: str, week: date = THIS_WEEK) -> None:
    await desk.plan.run(ChooseForWeek(item_ids=tuple(desk.plan.ids[each] for each in names), week=week))


async def test_a_time_in_the_calendar_never_makes_an_objective_done(desk: ReviewDesk) -> None:
    plan = desk.plan
    await plan.task("Call the bank")
    await plan.task("Write the report")
    move = await plan.task("Move", None, preset=Preset.PROJECT)
    await plan.task("Pack", None, parent_id=move)
    await plan.task("Rent a van", None, parent_id=move)
    await choose(desk, "Call the bank", "Write the report", "Move")
    await plan.replan()
    await plan.run(Complete(item_id=plan.ids["Write the report"]))
    await plan.run(Complete(item_id=plan.ids["Pack"]))

    await desk.comes(at(27, 16))

    bank, report, moving = (await desk.read())["objectives"]
    assert [each["how"] for each in (bank, report, moving)] == ["not_touched", "done", "partly_done"]
    assert bank["planned"]
    assert ([each["title"] for each in moving["done"]], [each["title"] for each in moving["left"]]) == (
        ["Pack"],
        ["Rent a van"],
    )

    path = f"last-week/{bank['item']['id']}"
    said = await desk.send(path, {"how": "done"}, "PUT")
    assert (said["value"]["objectives"][0]["how"], said["value"]["objectives"][0]["item"]["status"]) == ("done", "done")
    said = await desk.send(path, {"how": "not_touched"}, "PUT")
    assert said["value"]["objectives"][0]["item"]["status"] == "not_started"
    # What is left of a project stays, whatever you say of it
    said = await desk.send(f"last-week/{moving['item']['id']}", {"how": "done"}, "PUT")
    assert (said["value"]["objectives"][2]["how"], said["value"]["objectives"][2]["item"]["status"]) == (
        "done",
        "not_started",
    )
    assert "Move" not in titles(said["value"]["next_week"]["suggestions"])


async def test_you_go_on_from_where_you_stopped(desk: ReviewDesk) -> None:
    await desk.comes(FRIDAY)
    review = await desk.read()
    assert [each["kind"] for each in review["parts"]] == [
        "review.last_week",
        "review.goals",
        "review.loose_ends",
        "review.objectives",
        "coaching",
        "review.plan",
    ]
    assert (review["week"], review["at_part_id"]) == (NEXT_WEEK.isoformat(), None)

    stopped = review["parts"][3]["id"]
    await desk.send("at", {"part_id": stopped}, "PUT", 204)

    assert (await desk.read())["at_part_id"] == stopped
    await desk.send("at", {"part_id": review["id"]}, "PUT", 404)


async def test_its_card_stays_until_it_is_done_or_skipped(desk: ReviewDesk) -> None:
    await desk.comes(FRIDAY)
    first = await desk.read()
    # Run again, or on Monday, there is one review and its card
    await desk.plan.api.write(f"/api/automations/routines/{desk.routine}/run-now")
    await desk.rows("UPDATE wakes SET due_at = r.run_now_at FROM routines r WHERE r.id = routine_id RETURNING due_at")
    desk.plan.now = datetime.fromisoformat("2100-01-01T00:00:00+00:00")
    await desk.claim()
    desk.plan.now = at(28, 9)
    (card,) = await desk.cards()
    assert (await desk.read())["id"] == first["id"]

    # Starting it, or leaving it for later, keeps the card there
    assert (await desk.plan.answer(card, "start")).json()["value"]["card"]["state"] == "open"
    await desk.plan.api.write(f"/api/decisions/{card['id']}/dismiss", {"version": card["version"]})
    assert len(await desk.cards()) == 1

    # The next one takes its place at its own time alone
    await desk.comes(FRIDAY + timedelta(weeks=1))
    (card,) = await desk.cards()
    second = await desk.read()
    assert (second["week"], second["state"]) == ("2027-01-04", "open")
    skipped = (await desk.plan.answer(card, "skip")).json()
    assert (await desk.cards(), (await desk.read())["state"]) == ([], "skipped")
    await desk.send("done", status=409)

    await desk.undo(skipped)
    assert ((await desk.read())["state"], len(await desk.cards())) == ("open", 1)
    skipped = await desk.send("skip")
    # That week alone
    assert "already" in await desk.comes(FRIDAY + timedelta(weeks=1, hours=1))
    await desk.comes(FRIDAY + timedelta(weeks=2))
    assert ((await desk.read())["week"], len(await desk.cards())) == ("2027-01-11", 1)

    # Open again, it is the one to go on with, though a later one is done
    await desk.send("done")
    await desk.undo(skipped)
    assert ((await desk.read())["week"], len(await desk.cards())) == (second["week"], 1)


async def test_a_project_with_no_next_step_is_asked_about(desk: ReviewDesk) -> None:
    plan = desk.plan
    for name in ("Garden", "Shed", "Roof", "Cellar"):
        await plan.task(name, None, preset=Preset.PROJECT)
    await plan.task("Measure the cellar", None, parent_id=plan.ids["Cellar"])
    await desk.comes(FRIDAY)

    asked = (await desk.read())["loose_ends"]
    assert titles(asked) == ["Garden", "Shed", "Roof"]
    garden, shed, roof = (f"questions/{each['id']}" for each in asked)
    await desk.send(garden, {"answer": "next_week"}, status=422)
    await desk.send(garden, {"answer": "wait"})
    await desk.send(garden, {"answer": "wait"}, status=409)
    finished = await desk.send(roof, {"answer": "done"})
    added = await desk.send(shed, {"answer": "step", "step": "Buy planks"})

    ends = added["value"]["loose_ends"]
    assert [each["answer"] for each in ends] == ["wait", "step", "done"]
    suggested = added["value"]["next_week"]["suggestions"]
    assert (titles(suggested)[0], suggested[0]["why"]) == ("Buy planks", "you_said")
    await desk.undo(finished)
    assert (await desk.read())["loose_ends"][2]["answer"] is None


async def test_what_you_never_get_to_is_asked_about_until_the_third_time(desk: ReviewDesk) -> None:
    plan = desk.plan
    gate = await plan.task("Fix the gate")
    assert plan.space is not None
    turned = await plan.api.api.put(f"/api/slow-burn/spaces/{plan.space}", json={"on": True}, headers=write_headers())
    assert turned.status_code == 200, turned.text

    # Four weeks later, whatever day this test runs: added now, it was quiet since
    week = timedelta(weeks=1)
    start = datetime.fromisoformat("2100-01-01T16:00:00+00:00")
    for times in range(3):
        await desk.comes(start + times * week)
        (question,) = (await desk.read())["loose_ends"]
        assert (question["about"], question["item"]["id"]) == ("never", str(gate))
        if times:
            await desk.send(f"questions/{question['id']}", {"answer": "not_next_week"})
        # Not answered, it is passed over as the review ends
        await desk.send("done")

    await desk.comes(start + 3 * week)
    (question,) = (await desk.read())["loose_ends"]
    assert (question["about"], question["never"]["passed_over"]) == ("in_the_way", 3)
    said = await desk.send(f"questions/{question['id']}", {"answer": "first_step", "step": "Oil the hinge"})
    assert "Oil the hinge" in titles(said["value"]["next_week"]["suggestions"])


async def test_nothing_is_chosen_before_you_keep_it_nor_suggested_again_once_left(desk: ReviewDesk) -> None:
    plan = desk.plan
    await plan.task("Not done")
    given_up = await plan.task("Given up", None, preset=Preset.PROJECT)
    await plan.task("Its only step", parent_id=given_up)
    await plan.task("Taxes", due=date(2026, 12, 30))
    await plan.task("Insurance", due=date(2026, 12, 31))
    await choose(desk, "Not done", "Given up")
    await desk.comes(FRIDAY)

    next_week = (await desk.read())["next_week"]
    whys = [(each["item"]["title"], each["why"]) for each in next_week["suggestions"]]
    assert whys == [("Not done", "not_done"), ("Given up", "not_done"), ("Taxes", "due"), ("Insurance", "due")]
    assert (next_week["objectives"], next_week["suggested_min"]) == ([], 240)
    assert await desk.rows("SELECT id FROM week_objectives WHERE week = :week", week=NEXT_WEEK) == []

    ids = {name: str(item_id) for name, item_id in plan.ids.items()}
    kept = {"kept": [ids["Not done"], ids["Insurance"]], "left": [ids["Given up"], ids["Taxes"]]}
    settled = (await desk.send("objectives", kept))["value"]["next_week"]
    assert (titles(settled["objectives"]), settled["suggestions"], settled["kept_min"]) == (
        ["Not done", "Insurance"],
        [],
        120,
    )
    await desk.send("done")

    await desk.comes(FRIDAY + timedelta(weeks=1))
    # Nor in part, by the step of the project given up
    assert titles((await desk.read())["next_week"]["suggestions"]) == ["Not done", "Insurance"]
    # The week after that, it may be again
    await desk.comes(FRIDAY + timedelta(weeks=2))
    assert "Taxes" in titles((await desk.read())["next_week"]["suggestions"])


async def test_a_goal_that_is_behind_comes_first_after_what_is_due(desk: ReviewDesk) -> None:
    plan = desk.plan
    year: dict[str, Any] = {"time_box_start": date(2026, 1, 1), "time_box_end": date(2027, 1, 31)}
    await plan.task("Going well", None, preset=Preset.GOAL, **year)
    await plan.task("Well done", 6_000, parent_id=plan.ids["Going well"])
    await plan.run(Complete(item_id=plan.ids["Well done"]))
    await plan.task("Its next step", parent_id=plan.ids["Going well"])
    await plan.task("Falls behind", None, preset=Preset.GOAL, **year)
    await plan.task("Step behind", parent_id=plan.ids["Falls behind"])
    await plan.task("Taxes", due=date(2026, 12, 31))
    await desk.comes(FRIDAY)
    suggested = (await desk.read())["next_week"]["suggestions"]
    assert [(each["item"]["title"], each["why"]) for each in suggested] == [
        ("Taxes", "due"),
        ("Step behind", "goal"),
        ("Its next step", "goal"),
    ]


async def test_plan_my_week_plans_the_week_after_alone_with_one_undo(desk: ReviewDesk) -> None:
    plan = desk.plan
    await plan.task("Quote")
    await plan.task("Too long", 5000, splittable=False)
    await desk.comes(FRIDAY)
    await desk.send("objectives", {"kept": [str(plan.ids["Quote"]), str(plan.ids["Too long"])]})
    assert await plan.blocks() == {}

    started = await desk.send("plan", status=202)
    await plan.carry_out(UUID(started["id"]))

    planned = (await desk.read())["plan"]
    assert [each["item_id"] for each in planned["did_not_fit"]] == [str(plan.ids["Too long"])]
    (quote,) = (await plan.blocks()).values()
    assert at(28, 0) <= quote[0] < at(28, 0) + timedelta(weeks=1)
    await desk.undo(planned["run"])
    assert (await plan.blocks(), (await desk.read())["plan"]["run"]["undone"]) == ({}, True)


async def test_without_the_calendar_everything_but_the_plan_works(desk: ReviewDesk) -> None:
    plan = desk.plan
    await plan.task("Quote")
    await choose(desk, "Quote")
    await desk.comes(FRIDAY)
    plan.desk.google.events.refuses[ME] = (403, {})
    await plan.desk.copy.sync(plan.now + timedelta(minutes=30))

    review = await desk.read()
    assert (titles(review["objectives"]), review["next_week"]["free_min"]) == (["Quote"], None)
    await desk.send("objectives", {"kept": [str(plan.ids["Quote"])]})
    await plan.carry_out(UUID((await desk.send("plan", status=202))["id"]))
    assert (await desk.read())["plan"]["run"]["refusal"]["why"] == "calendar_unread"
    assert await plan.blocks() == {}


async def test_opened_in_a_chat_it_is_the_same_review(desk: ReviewDesk) -> None:
    plan = desk.plan
    await plan.task("Quote")
    async with agent_run(plan.work, plan.client) as run:
        opened = await call_tool(run, "review_open", {})
        assert opened.status == "done", opened.content
        said = {"review_id": opened.content["id"], "kept": [str(plan.ids["Quote"])]}
        assert (await call_tool(run, "review_keep_objectives", said)).status == "done"

    # At its own time, there is no second one
    assert "already" in await desk.comes(FRIDAY)
    review = await desk.read()
    assert (review["id"], titles(review["next_week"]["objectives"])) == (opened.content["id"], ["Quote"])
    assert len(await desk.cards()) == 1
