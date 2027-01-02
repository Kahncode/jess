"""Goals and their numbers (features §3, D204): where each is, where it should be by now, and what changes that."""

from datetime import UTC, date, datetime
from fractions import Fraction
from typing import Any
from uuid import UUID

import pytest
from httpx2 import AsyncClient

from jess.commands.goals.standing import Going, Line
from jess.commands.items.common import Preset
from jess.commands.items.lifecycle import Complete, Drop
from jess.commands.items.links import Link, LinkKind
from jess.commands.items.lists import progress_of
from jess.commands.series import clock
from jess.db.database import Database
from tests.conftest import ScratchDatabase, write_headers
from tests.items import item, run, space

YEAR = {"time_box_start": date(2027, 1, 1), "time_box_end": date(2027, 12, 31)}
# 91 of its 364 days
QUARTER = date(2027, 4, 2)
ASKED = {"method": "asked", "asked_every": "weekly"}


@pytest.mark.parametrize(
    ("start", "target", "ends_on", "value", "going"),
    [
        (0, 100, YEAR["time_box_end"], 15, Going.BEHIND),
        (0, 100, YEAR["time_box_end"], 25, Going.ON_TRACK),
        (0, 100, YEAR["time_box_end"], 100, Going.REACHED),
        # One that goes down: 90 kg to 70, so 85 by now
        (90, 70, YEAR["time_box_end"], 86, Going.BEHIND),
        (90, 70, YEAR["time_box_end"], 85, Going.ON_TRACK),
        (90, 70, YEAR["time_box_end"], 69, Going.REACHED),
        # Past its date, and a date that is its first day
        (0, 100, date(2027, 3, 1), 99, Going.BEHIND),
        (0, 100, YEAR["time_box_start"], 99, Going.BEHIND),
        # Without a date it is never behind, and can still be reached
        (0, 100, None, -5, Going.UNKNOWN),
        (0, 100, None, 100, Going.REACHED),
        (0, 100, YEAR["time_box_end"], None, Going.UNKNOWN),
    ],
)
def test_a_goal_is_judged_by_a_straight_line(
    start: int, target: int, ends_on: date | None, value: int | None, going: Going
) -> None:
    line = Line(Fraction(start), Fraction(target), YEAR["time_box_start"], ends_on)
    assert line.going(None if value is None else Fraction(value), QUARTER) is going


@pytest.fixture(autouse=True)
def _at_a_quarter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(clock, "now", lambda: datetime(2027, 4, 2, 12, tzinfo=UTC))


async def read(api: AsyncClient, goal: UUID) -> dict[str, Any]:
    answer = await api.get(f"/api/goals/{goal}")
    assert answer.status_code == 200, answer.text
    return answer.json()


async def write(api: AsyncClient, method: str, path: str, body: object = None, status: int = 200) -> dict[str, Any]:
    answer = await api.request(method, f"/api/{path}", json=body, headers=write_headers())
    assert answer.status_code == status, answer.text
    return answer.json()


async def test_without_a_measure_a_goal_is_at_the_work_done_for_it(
    api: AsyncClient, database: Database, user_id: UUID
) -> None:
    async with database.transaction(user_id=user_id) as session:
        home = await space(session, "Home")
        goal = await item(session, "A garden to eat from", preset=Preset.GOAL, space_id=home, **YEAR)
    empty = await read(api, goal.id)
    assert (empty["value"], empty["nothing_serves"], empty["going"]) == (None, True, "unknown")

    async with database.transaction(user_id=user_id) as session:
        beds = await item(session, "Raised beds", preset=Preset.PROJECT, space_id=home)
        planks = await item(session, "Buy planks", parent_id=beds.id, estimate_min=60)
        await item(session, "Build them", parent_id=beds.id, estimate_min=180)
        # It serves the goal, and is in what serves it: counted once
        for each in (beds.id, planks.id):
            await run(session, Link(kind=LinkKind.SERVES, from_item_id=each, to_item_id=goal.id))
        await run(session, Complete(item_id=planks.id))
    first = await read(api, goal.id)
    assert (first["value"], first["should_be"], first["going"]) == (25, 25, "on_track")

    async with database.transaction(user_id=user_id) as session:
        seeds = await item(session, "Sow the seeds", parent_id=goal.id, estimate_min=60)
    more = await read(api, goal.id)
    assert (more["value"], more["going"]) == (20, "behind")
    async with database.transaction(user_id=user_id) as session:
        await run(session, Complete(item_id=seeds.id))
    assert (await read(api, goal.id))["value"] == 40


async def test_a_measure_is_set_read_and_taken_back(api: AsyncClient, database: Database, user_id: UUID) -> None:
    async with database.transaction(user_id=user_id) as session:
        goal = await item(session, "Be fit", preset=Preset.OBJECTIVE, space_id=await space(session, "Home"), **YEAR)
        weight = await item(session, "Weigh less", preset=Preset.GOAL, parent_id=goal.id, **YEAR)
        runs = await item(session, "Run often", preset=Preset.GOAL, parent_id=goal.id, **YEAR)
        boxes = await item(session, "Sort the boxes", preset=Preset.GOAL, parent_id=goal.id, **YEAR)
        for each in (runs, boxes):
            once = await item(session, "Once", parent_id=each.id)
            await run(session, Complete(item_id=once.id))

    measure = {"name": "Weight", "unit": "kg", "target": 70, **ASKED}
    await write(api, "PUT", f"goals/{weight.id}/measure", measure | {"start": 70}, 422)
    await write(api, "PUT", f"goals/{weight.id}/measure", measure | {"start": 90})
    counted = {"name": "Runs", "target": 40, "method": "derived"}
    set_runs = await write(api, "PUT", f"goals/{runs.id}/measure", counted)
    left = {"name": "Boxes left", "start": 30, "target": 0, "method": "derived"}
    await write(api, "PUT", f"goals/{boxes.id}/measure", left)
    await write(api, "POST", f"goals/{runs.id}/readings", {"value": 3}, 409)
    await write(api, "POST", f"goals/{weight.id}/readings", {"value": 88, "at": "2027-02-01T08:00:00Z"})
    await write(api, "POST", f"goals/{weight.id}/readings", {"value": "84.5", "at": "2027-03-01T08:00:00Z"})

    # An objective shows its key results
    shown = await read(api, goal.id)
    assert [(each["title"], each["value"], each["going"]) for each in shown["key_results"]] == [
        ("Weigh less", 84.5, "on_track"),
        # None since January: it was done on the day this test runs, in another year
        ("Run often", 1, "behind"),
        # It goes down by one for each
        ("Sort the boxes", 29, "behind"),
    ]
    told = await read(api, weight.id)
    assert (told["should_be"], told["read_at"]) == (85, "2027-03-01T08:00:00Z")
    assert [(each["value"], each["source"]) for each in told["readings"]] == [(84.5, "you"), (88, "you")]

    # Another target is the same number; another unit is another
    await write(api, "PUT", f"goals/{weight.id}/measure", measure | {"start": 90, "target": 60})
    assert len((await read(api, weight.id))["readings"]) == 2
    pounds = await write(api, "PUT", f"goals/{weight.id}/measure", measure | {"start": 198, "unit": "lb"})
    assert (await read(api, weight.id))["value"] is None
    await write(api, "POST", f"activity/{pounds['change_set_id']}/undo")
    assert (await read(api, weight.id))["value"] == 84.5
    await write(api, "POST", f"activity/{set_runs['change_set_id']}/undo")
    assert (await read(api, runs.id))["measure"] is None


async def test_every_open_goal_is_listed_however_deep_it_is(
    api: AsyncClient, database: Database, user_id: UUID
) -> None:
    async with database.transaction(user_id=user_id) as session:
        year = await item(session, "Year", preset=Preset.GOAL, space_id=await space(session, "Home"), **YEAR)
        quarter = await item(session, "Quarter", preset=Preset.OBJECTIVE, parent_id=year.id, **YEAR)
        result = await item(session, "Key result", preset=Preset.GOAL, parent_id=quarter.id, **YEAR)
        await item(session, "A task", parent_id=result.id)

    listed = (await api.get("/api/goals")).json()
    assert [(each["title"], each["going"]) for each in listed] == [
        ("Year", "behind"),
        ("Quarter", "behind"),
        ("Key result", "behind"),
    ]


async def test_without_a_start_the_line_begins_at_the_first_reading(
    api: AsyncClient, database: Database, user_id: UUID
) -> None:
    async with database.transaction(user_id=user_id) as session:
        goal = await item(session, "Save", preset=Preset.GOAL, space_id=await space(session, "Home"), **YEAR)
    await write(api, "PUT", f"goals/{goal.id}/measure", {"name": "Saved", "target": 1000, **ASKED})
    await write(api, "POST", f"goals/{goal.id}/readings", {"value": 400})
    told = await read(api, goal.id)
    assert (told["start"], told["starts_on"], told["going"]) == (400, "2027-04-02", "on_track")


async def test_a_project_says_when_its_open_work_grew(
    database: Database, user_id: UUID, migrated_database: ScratchDatabase
) -> None:
    async with database.transaction(user_id=user_id) as session:
        home = await space(session, "Home")
        grows, shrinks, splits, new = [
            await item(session, name, preset=Preset.PROJECT, space_id=home)
            for name in ("Grows", "Shrinks", "Splits", "New")
        ]
        old = [await item(session, "Old", parent_id=each.id, estimate_min=60) for each in (grows, shrinks, splits)]
        dropped = await item(session, "Dropped since", parent_id=shrinks.id, estimate_min=60)
    with migrated_database.owner_connection() as owner:
        ids = [each.id for each in (grows, shrinks, splits, *old, dropped)]
        # Only the command layer writes an item, and no command sets when it was made
        owner.execute("ALTER TABLE items DISABLE TRIGGER USER")
        owner.execute("UPDATE items SET created_at = now() - interval '60 days' WHERE id = ANY(%s)", (ids,))
        owner.execute("ALTER TABLE items ENABLE TRIGGER USER")
    async with database.transaction(user_id=user_id) as session:
        await run(session, Drop(item_id=dropped.id))
        await item(session, "More", parent_id=grows.id, estimate_min=90)
        await item(session, "In its place", parent_id=shrinks.id, estimate_min=45)
        for step in ("First half", "Second half"):
            await item(session, step, parent_id=old[2].id, estimate_min=30)
        await item(session, "Setting up", parent_id=new.id, estimate_min=500)
        progress = await progress_of(session, [grows.id, shrinks.id, splits.id, new.id])
    assert [progress[each.id].grew_min for each in (grows, shrinks, splits, new)] == [90, 0, 0, 0]


async def test_a_projects_share_done_goes_by_time_with_half_an_hour_for_a_task_without_a_length(
    database: Database, user_id: UUID
) -> None:
    async with database.transaction(user_id=user_id) as session:
        house = await item(session, "House", preset=Preset.PROJECT, space_id=await space(session, "Home"))
        short = await item(session, "No length", parent_id=house.id)
        await item(session, "Long", parent_id=house.id, estimate_min=90)
        await run(session, Complete(item_id=short.id))
        progress = await progress_of(session, [house.id])
    assert progress[house.id].share_done == 30 / 120
