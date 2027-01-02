"""Days longer than your limit, for urgent work only, and a day you keep to it (features §7, D205)."""

from collections.abc import AsyncIterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.planning.over import read_over_limit
from jess.commands.planning.runs import PlanRunStatus
from jess.commands.scheduling.kinds import LimitDayRule
from jess.commands.scheduling.rules import AddRule, RemoveRule
from jess.commands.series import clock
from jess.db.database import Database
from jess.settings import JessSettings
from tests.calendar_copy import NOW
from tests.planning_desk import PlanningDesk, at, planning_desk

TODAY = date(2026, 12, 24)


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[PlanningDesk]:
    """Two hours a day at most, a call of one today, and no other day to work on this week."""
    monkeypatch.setattr(clock, "now", lambda: NOW)
    async with planning_desk(settings, database, user_id, tmp_path) as desk:
        desk.busy("Call", at(24, 11), at(24, 12))
        desk.busy("Away", at(25, 0), at(28, 0), eventType="outOfOffice")
        await desk.run(AddRule(parameters=LimitDayRule(minutes=120)))
        yield desk


async def shown(desk: PlanningDesk) -> dict[str, Any]:
    return (await desk.api.api.get("/api/plan")).json()


async def test_a_day_kept_to_your_limit_stays_so_until_you_undo_it(desk: PlanningDesk) -> None:
    await desk.task("Quote", 180, due=TODAY)
    await desk.task("Photos", 60)
    planned = await desk.replan()
    assert planned.result is not None
    [longer] = planned.result.over_limit
    assert (longer.day, longer.minutes, [each.title for each in longer.because]) == (TODAY, 120, ["Quote"])
    before, events, plan_before = await desk.blocks(), desk.events(), await shown(desk)
    assert before.keys() == {"Quote"}
    assert plan_before["over_limit"] == [longer.model_dump(mode="json")]
    path = "/api/plan/days/{}/keep-to-limit"
    # Yesterday is over, and next week isn't planned
    for day in ("2026-12-23", "2026-12-28"):
        refused = await desk.api.write(path.format(day))
        assert (refused.status_code, refused.json()["error"]) == (409, "nothing_to_keep")

    asked = await desk.api.write(path.format(TODAY))
    assert asked.status_code == 202, asked.text
    kept = await desk.carry_out(UUID(asked.json()["id"]))

    assert kept.status is PlanRunStatus.PLANNED, kept.refusal
    there = await desk.blocks()
    assert there.keys() == {"Photos"}
    plan = await shown(desk)
    assert plan["over_limit"] == []
    [left] = plan["did_not_fit"]
    assert (left["title"], left["ways_out"]) == ("Quote", ["next_week", "drop"])
    assert [each["kind"] for each in await desk.cards()] == ["plan.no_fit"]
    # A later replan keeps to it too
    assert (await desk.replan()).change_set_id is None
    assert await desk.blocks() == there

    assert kept.change_set_id is not None
    assert (await desk.desk.undo(kept.change_set_id)).status_code == 200
    assert (await desk.blocks(), desk.events()) == (before, events)
    # What is shown is the plan before again
    undone = await shown(desk)
    assert [undone[each] for each in ("over_limit", "did_not_fit")] == [
        plan_before["over_limit"],
        plan_before["did_not_fit"],
    ]
    assert (await desk.replan()).change_set_id is None
    assert (await shown(desk))["over_limit"] == [longer.model_dump(mode="json")]


async def test_a_limit_for_some_days_is_kept_to_on_those_alone(desk: PlanningDesk) -> None:
    await desk.task("Quote", 180, due=TODAY)

    async def keep_today(weekday: int) -> int:
        [limit] = [each for each in (await desk.api.api.get("/api/rules")).json() if each["parameters"].get("minutes")]
        await desk.run(RemoveRule(rule_id=UUID(limit["id"])))
        await desk.run(AddRule(parameters=LimitDayRule(minutes=120, days=(weekday,))))
        return (await desk.api.write(f"/api/plan/days/{TODAY}/keep-to-limit")).status_code

    assert await keep_today(TODAY.weekday() + 1) == 409
    assert await keep_today(TODAY.weekday()) == 202


@pytest.mark.parametrize("due", [None, TODAY])
async def test_a_displaced_block_makes_a_day_longer_only_when_it_is_due(desk: PlanningDesk, due: date | None) -> None:
    await desk.task("Quote", 60, due=due)
    await desk.replan()
    before = await desk.blocks()
    desk.busy("Visit", *before["Quote"][:2])
    await desk.poll()

    await desk.keep()

    moved = (await desk.blocks())["Quote"] != before["Quote"]
    # The other stays, and its card says so
    assert (moved, len(await desk.cards())) == ((True, 0) if due else (False, 1))
    # The plan says which day is longer, though no replan made it so
    longer = [(each["day"], each["minutes"]) for each in (await shown(desk))["over_limit"]]
    assert longer == ([(str(TODAY), 60)] if due else [])
    planned = (await desk.replan()).result
    assert planned is not None
    assert [(str(each.day), each.minutes) for each in planned.over_limit] == longer


async def test_the_days_over_your_limit_are_those_of_the_blocks_as_they_are_now(desk: PlanningDesk) -> None:
    await desk.task("Quote", 180, due=TODAY)
    await desk.replan()
    [longer] = (await shown(desk))["over_limit"]
    starts_at, ends_at, _ = (await desk.blocks())["Quote"]

    # Under way, it is still what the day is longer for
    desk.now = starts_at + timedelta(minutes=30)
    async with desk.work.transaction() as session:
        assert [each.model_dump(mode="json") for each in await read_over_limit(session, desk.now) or []] == [longer]

    desk.now = NOW
    await desk.move("Quote", starts_at + timedelta(days=1), ends_at + timedelta(days=1))
    assert (await shown(desk))["over_limit"] == []
