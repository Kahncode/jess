"""The goals review (features §10, D208): when it comes, how goals went, what it suggests, and the end of the year."""

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.goals.measuring import SetMeasure
from jess.commands.goals.readings import AddReading
from jess.commands.items.common import Preset
from jess.commands.items.lifecycle import Complete, Drop
from jess.commands.items.links import Link, LinkKind
from jess.commands.reviews.kinds import ReviewKind
from jess.db.database import Database
from jess.settings import JessSettings
from jess.tools.executor import call_tool
from tests.agent_run import agent_run
from tests.conftest import write_headers
from tests.planning_desk import at, planning_desk
from tests.review_desk import ReviewDesk

# The first work day of the last week of 2026, and of March
MONDAY, MARCH = at(28, 9), datetime(2027, 3, 29, 7, tzinfo=UTC)
TWO_HOURS = timedelta(hours=2)
THIS_YEAR: dict[str, Any] = {"time_box_start": date(2026, 1, 1), "time_box_end": date(2026, 12, 31)}
NEXT_YEAR: dict[str, Any] = {"time_box_start": date(2027, 1, 1), "time_box_end": date(2027, 12, 31)}
LAST_QUARTER: dict[str, Any] = {"time_box_start": date(2026, 10, 1), "time_box_end": date(2026, 12, 31)}
FIRST_QUARTER: dict[str, Any] = {"time_box_start": date(2027, 1, 1), "time_box_end": date(2027, 3, 31)}


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[ReviewDesk]:
    async with planning_desk(settings, database, user_id, tmp_path) as plan:
        yield await ReviewDesk.set_up(plan, monkeypatch, ReviewKind.GOALS)


async def goal(desk: ReviewDesk, title: str, preset: Preset = Preset.GOAL, **fields: Any) -> UUID:  # noqa: ANN401
    return await desk.plan.task(title, None, preset=preset, **fields)


async def serves(desk: ReviewDesk, item: UUID, goal_id: UUID) -> None:
    await desk.plan.run(Link(kind=LinkKind.SERVES, from_item_id=item, to_item_id=goal_id))


async def measured(desk: ReviewDesk, item: UUID, name: str, target: int, value: int | None = None) -> None:
    """A number you say each month, from 0."""
    how = {"method": "asked", "asked_every": "monthly"}
    await desk.plan.run(SetMeasure.model_validate({"item_id": item, "name": name, "start": 0, "target": target} | how))
    if value is not None:
        await desk.plan.run(AddReading.model_validate({"item_id": item, "value": value}))


async def due_at(desk: ReviewDesk) -> list[datetime]:
    query = "SELECT due_at FROM wakes w JOIN routines r ON r.id = w.routine_id WHERE r.name = :name"
    return [each["due_at"] for each in await desk.rows(query, name=desk.routine)]


def named(found: list[dict[str, Any]], title: str) -> dict[str, Any]:
    """Of the goals or objectives of a review, the one with this title."""
    return next(each for each in found if each["goal"]["title"] == title)


async def test_it_comes_only_with_a_goal_for_the_year(desk: ReviewDesk) -> None:
    await goal(desk, "Run 10 km by June", due=date(2027, 6, 30))
    await desk.keep_time()
    assert (await due_at(desk), desk.plan.events()) == ([], {})

    await goal(desk, "Be fit", **THIS_YEAR)
    assert await due_at(desk) == [MONDAY]
    assert await desk.rows("SELECT id FROM procrastinate_jobs WHERE task_name = 'reviews.keep_time'")
    await desk.keep_time()
    assert list(desk.plan.events().values()) == [("Goals review", MONDAY, MONDAY + TWO_HOURS)]

    await desk.plan.run(Drop(item_id=desk.plan.ids["Be fit"]))
    await desk.keep_time()
    assert (await due_at(desk), desk.plan.events()) == ([], {})


async def test_moving_its_event_moves_it_and_its_length_is_yours(desk: ReviewDesk) -> None:
    await goal(desk, "Be fit", **THIS_YEAR)
    await desk.keep_time()
    (event_id,) = desk.plan.events()
    (routine,) = [
        each for each in (await desk.plan.api.api.get("/api/routines")).json() if each["runs_as"] == desk.routine
    ]
    parts = [{"id": each["id"], "part": each["part"]} for each in routine["parts"]]
    spec = {"name": "Goals", "schedule": routine["schedule"], "answered": True, "parts": parts, "length_min": 90}
    path = f"/api/routines/{routine['id']}"
    changed = await desk.plan.api.api.put(path, json=spec, headers=write_headers())
    assert changed.status_code == 200, changed.text
    await desk.keep_time()
    assert desk.plan.events()[event_id][1:] == (MONDAY, MONDAY + timedelta(minutes=90))

    desk.plan.move_in_google(event_id, at(29, 14), at(29, 15))
    await desk.keep_time()
    assert await due_at(desk) == [at(29, 14)]
    assert desk.plan.events()[event_id][1:] == (at(29, 14), at(29, 15))
    await desk.comes(at(29, 14))
    assert ((await desk.read())["quarter"], len(await desk.cards())) == ("2027-01-01", 1)


async def test_an_objective_is_as_its_number_says_until_you_say_otherwise(desk: ReviewDesk) -> None:
    fit = await goal(desk, "Be fit", **THIS_YEAR)
    for title, value in (("Run 15 km", 16), ("Swim 1 km", 0), ("Lift 50 kg", 20)):
        one = await goal(desk, title, Preset.OBJECTIVE, **LAST_QUARTER)
        await serves(desk, one, fit)
        await measured(desk, one, title, 15, value)
    # By its key results, each with its own number
    health = await goal(desk, "Eat well", Preset.OBJECTIVE, **LAST_QUARTER)
    for title in ("Cook", "Less sugar"):
        await measured(desk, await goal(desk, title, parent_id=health), title, 10, 10)
    await desk.comes(MONDAY)

    found = (await desk.read())["objectives"]
    assert {each["goal"]["title"]: each["how"] for each in found} == {
        "Run 15 km": "reached",
        "Swim 1 km": "not_reached",
        "Lift 50 kg": "reached",
        "Eat well": "reached",
    }
    assert [each["title"] for each in named(found, "Run 15 km")["serves"]] == ["Be fit"]

    said = await desk.send(f"last-quarter/{desk.plan.ids['Run 15 km']}", {"how": "partly_reached"}, "PUT")
    run = named(said["value"]["objectives"], "Run 15 km")
    assert (run["how"], run["found"]) == ("partly_reached", "reached")
    suggested = {each["title"] for each in said["value"]["next_quarter"]["suggestions"]}
    assert suggested == {"Run 15 km", "Swim 1 km"}
    await desk.undo(said)
    assert named((await desk.read())["objectives"], "Run 15 km")["how"] == "reached"


async def test_what_you_keep_is_an_objective_of_the_quarter_for_its_goal(desk: ReviewDesk) -> None:
    fit = await goal(desk, "Be fit", **NEXT_YEAR)
    await measured(desk, fit, "Longest run", 40)
    house = await goal(desk, "A better house", **NEXT_YEAR)
    roof = await desk.plan.task("The roof", None, preset=Preset.PROJECT)
    await serves(desk, roof, house)
    late = await goal(desk, "Swim 1 km", Preset.OBJECTIVE, **FIRST_QUARTER)
    await serves(desk, late, fit)
    desk.plan.now = MARCH - timedelta(days=1)
    await desk.plan.run(AddReading.model_validate({"item_id": fit, "value": 4}))
    await desk.comes(MARCH)

    ahead = (await desk.read())["next_quarter"]
    suggested = [(each["title"], each["why"], each["serves"][0]["title"]) for each in ahead["suggestions"]]
    # 91 of the 275 days left, from 4 to 40: 12 more
    assert suggested == [
        ("Swim 1 km", "not_reached", "Be fit"),
        ("Longest run: 16", "goal", "Be fit"),
        ("Finish The roof", "goal", "A better house"),
    ]
    assert ahead["objectives"] == []

    added = {"goal_id": str(house), "title": "Paint the door"}
    body = {"kept": [str(late), str(fit)], "left": [str(roof)], "added": [added]}
    settled = (await desk.send("next-quarter", body))["value"]["next_quarter"]
    assert settled["suggestions"] == []
    # The quarter it wasn't reached in still has it, and still takes your word
    assert named((await desk.read())["objectives"], "Swim 1 km")["how"] == "not_reached"
    said = await desk.send(f"last-quarter/{late}", {"how": "partly_reached"}, "PUT")
    assert named(said["value"]["objectives"], "Swim 1 km")["how"] == "partly_reached"
    objectives = {each["title"]: each for each in settled["objectives"]}
    assert objectives.keys() == {"Swim 1 km", "Longest run: 16", "Paint the door"}
    run = objectives["Longest run: 16"]
    assert (run["starts_on"], run["ends_on"], run["start"], run["target"]) == ("2027-04-01", "2027-06-30", 4, 16)
    links = await desk.rows("SELECT from_item_id FROM item_links WHERE to_item_id = :goal", goal=fit)
    assert str(run["id"]) in {str(each["from_item_id"]) for each in links}
    not_yearly = {"goal_id": str(late), "title": "Anything"}
    await desk.send("next-quarter", {"added": [not_yearly]}, status=422)


async def test_the_last_review_of_the_year_ends_its_goals_and_sets_the_next(desk: ReviewDesk) -> None:
    fit, read, learn = [await goal(desk, title, **THIS_YEAR) for title in ("Be fit", "Read more", "Learn Dutch")]
    race, often = await desk.plan.task("Find a race", parent_id=fit), await goal(desk, "Run often", parent_id=fit)
    await measured(desk, often, "Runs", 50, 20)
    # Halfway through the move, the race would wait for itself: through its goal, and what ends with it
    for blocker, blocked in ((often, race), (race, fit)):
        await desk.plan.run(Link(kind=LinkKind.BLOCKS, from_item_id=blocker, to_item_id=blocked))
    club = await desk.plan.task("Join a club")
    await serves(desk, club, fit)
    await measured(desk, read, "Books", 20, 20)
    await desk.plan.task("Book a course", parent_id=learn)
    await desk.comes(MONDAY)
    assert (await desk.read())["closes_the_year"]

    after = {"title": "Run a marathon", "measure": {"name": "Longest run", "target": 42, "method": "derived"}}
    ended = await desk.send(f"year/{fit}", {"how": "partly_reached", "after": after})
    await desk.send("next-year", {"space_id": str(desk.plan.space), "goal": {"title": "Sing"}})
    done = await desk.send("done")
    how = {each["goal"]["title"]: (each["how"], each["goal"]["status"]) for each in done["value"]["year"]}
    assert how == {
        "Be fit": ("partly_reached", "done"),
        "Read more": ("reached", "done"),
        "Learn Dutch": ("not_reached", "done"),
    }
    marathon, sing = done["value"]["next_year"]
    assert [(each["title"], each["starts_on"], each["ends_on"]) for each in (marathon, sing)] == [
        ("Run a marathon", "2027-01-01", "2027-12-31"),
        ("Sing", "2027-01-01", "2027-12-31"),
    ]
    assert marathon["measure"]["name"] == "Longest run"
    # What was still to do for a goal goes on, in the next one or by itself; its key result ended with it
    query = "SELECT title, parent_id, status FROM items WHERE title IN ('Find a race', 'Run often', 'Book a course')"
    rows = {each["title"]: (str(each["parent_id"]), each["status"]) for each in await desk.rows(query)}
    assert rows == {
        "Find a race": (marathon["id"], "not_started"),
        "Run often": (str(fit), "done"),
        "Book a course": ("None", "not_started"),
    }
    links = await desk.rows("SELECT to_item_id FROM item_links WHERE from_item_id = :club", club=club)
    assert {str(each["to_item_id"]) for each in links} == {str(fit), marathon["id"]}

    await desk.undo(done)
    review = await desk.read()
    assert (review["state"], named(review["year"], "Learn Dutch")["goal"]["status"]) == ("open", "not_started")
    await desk.undo(ended)
    review = await desk.read()
    assert [each["title"] for each in review["next_year"]] == ["Sing"]
    assert named(review["year"], "Be fit")["goal"]["status"] == "not_started"


async def test_what_comes_after_a_goal_long_over_is_for_the_year_to_come(desk: ReviewDesk) -> None:
    old = await goal(desk, "Learn Dutch", time_box_start=date(2025, 1, 1), time_box_end=date(2025, 12, 31))
    await desk.comes(MONDAY)
    await desk.send(f"year/{old}", {"how": "not_reached", "after": {"title": "Try again"}})
    (again,) = (await desk.send("done"))["value"]["next_year"]
    assert (again["starts_on"], again["ends_on"], again["status"]) == ("2027-01-01", "2027-12-31", "not_started")


async def test_only_the_last_one_ends_a_year(desk: ReviewDesk) -> None:
    fit = await goal(desk, "Be fit", **NEXT_YEAR)
    await desk.comes(MARCH)
    review = await desk.read()
    assert (review["closes_the_year"], named(review["year"], "Be fit")["is_over"]) == (False, False)
    await desk.send(f"year/{fit}", {"how": "reached"}, status=409)
    await desk.send("next-year", {"space_id": str(desk.plan.space), "goal": {"title": "Sing"}}, status=409)


async def test_what_stalled_is_asked_about_once_each(desk: ReviewDesk) -> None:
    plan = desk.plan
    await goal(desk, "Nothing for it", **NEXT_YEAR)
    behind = await goal(desk, "Falls behind", **NEXT_YEAR)
    await plan.task("A long way", parent_id=behind)
    well = await goal(desk, "Going well", **NEXT_YEAR)
    await plan.task("Most of it", 6_000, parent_id=well)
    await plan.run(Complete(item_id=plan.ids["Most of it"]))
    for title, before, now in (("Still", 5, 5), ("Moving", 5, 6)):
        part = await goal(desk, title, parent_id=well)
        await measured(desk, part, title, 10)
        for day, value in ((date(2026, 12, 20), before), (date(2027, 2, 1), now)):
            plan.now = datetime(day.year, day.month, day.day, 12, tzinfo=UTC)
            await plan.run(AddReading.model_validate({"item_id": part, "value": value}))
    await plan.task("The rest", 60, parent_id=well)
    await desk.comes(MARCH)

    asked = (await desk.read())["stalled"]
    assert {each["item"]["title"]: each["about"] for each in asked} == {
        "Nothing for it": "nothing_serves",
        "Falls behind": "behind",
        "Still": "not_moved",
    }
    ids = {each["item"]["title"]: f"questions/{each['id']}" for each in asked}
    await desk.send(ids["Still"], {"answer": "leave_alone"}, status=422)
    stepped = await desk.send(ids["Falls behind"], {"answer": "step", "step": "Start small"})
    assert {each["answer"] for each in stepped["value"]["stalled"]} == {"step", None}
    given_up = await desk.send(ids["Nothing for it"], {"answer": "give_up"})
    assert "Nothing for it" not in {each["goal"]["title"] for each in given_up["value"]["year"]}


async def test_done_and_skip_close_its_card_and_undo_brings_both_back(desk: ReviewDesk) -> None:
    await goal(desk, "Be fit", **NEXT_YEAR)
    # Opened in a chat before its time, it is the same one
    async with agent_run(desk.plan.work, desk.plan.client) as run:
        desk.plan.now = MARCH - timedelta(days=10)
        opened = await call_tool(run, "goals_review_open", {})
        assert opened.status == "done", opened.content
    assert "already" in await desk.comes(MARCH)
    review = await desk.read()
    assert review["id"] == opened.content["review"]["id"]
    await desk.send("at", {"part_id": review["parts"][1]["id"]}, "PUT", 204)
    assert (await desk.read())["at_part_id"] == review["parts"][1]["id"]

    for end, state in (("done", "done"), ("skip", "skipped")):
        ended = await desk.send(end)
        assert ((await desk.read())["state"], await desk.cards()) == (state, [])
        await desk.send("done", status=409)
        await desk.undo(ended)
        assert ((await desk.read())["state"], len(await desk.cards())) == ("open", 1)
    await desk.send("skip")
    # The next comes in June
    await desk.comes(datetime(2027, 6, 28, 7, tzinfo=UTC))
    assert ((await desk.read())["quarter"], len(await desk.cards())) == ("2027-07-01", 1)
    # It isn't a weekly review
    answer = await desk.plan.api.api.get(f"/api/reviews/{review['id']}")
    assert answer.status_code == 404
