"""The first plan (features §4b, §7): shown before it is written, then written exactly as shown, on your yes alone."""

from collections.abc import AsyncIterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.planning.result import PlanResult
from jess.commands.planning.runs import PlanRunKind, PlanRunStatus, PlanRunView
from jess.commands.series import clock
from jess.db.database import Database
from jess.settings import JessSettings
from tests.calendar_copy import NOW
from tests.calendar_desk import calendar_desk
from tests.planning_desk import PlanningDesk, at, planning_desk


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[PlanningDesk]:
    monkeypatch.setattr(clock, "now", lambda: NOW)
    async with planning_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def ask(desk: PlanningDesk, path: str = "/api/plan/first") -> PlanRunView:
    started = await desk.api.write(path)
    assert started.status_code == 202, started.text
    return await desk.carry_out(UUID(started.json()["id"]))


async def keep(desk: PlanningDesk, shown: PlanRunView) -> PlanRunView:
    return await ask(desk, f"/api/plan/first/{shown.id}/keep")


def shown_in(run: PlanRunView) -> dict[str, tuple[Any, Any]]:
    assert isinstance(run.result, PlanResult), run.refusal
    return {each.title: (each.now.starts_at, each.now.ends_at) for each in run.result.added}


async def planned(desk: PlanningDesk) -> dict[str, tuple[Any, Any]]:
    return {title: (start, end) for title, (start, end, _) in (await desk.blocks()).items()}


async def has_plan(desk: PlanningDesk) -> bool:
    return (await desk.api.api.get("/api/plan/first")).json()["kept"]


async def test_nothing_is_written_before_the_yes_then_exactly_what_was_shown(desk: PlanningDesk) -> None:
    desk.busy("Dentist", at(24, 12), at(24, 17))
    for number in range(3):
        await desk.task(f"Task {number}", 60 + 30 * number)
    await desk.task("Think", None)
    desk.desk.google.writes.clear()

    shown = await ask(desk)

    assert (shown.kind, shown.status, shown.change_set_id) == (PlanRunKind.PREVIEW, PlanRunStatus.PLANNED, None)
    assert shown_in(shown).keys() == {"Task 0", "Task 1", "Task 2"}
    assert shown.result is not None
    assert [each.title for each in shown.result.did_not_fit] == ["Think"]
    assert (await desk.blocks(), desk.events(), desk.desk.google.writes) == ({}, {}, [])
    assert not await has_plan(desk)
    # Nor does it count as a plan that Jess keeps up by itself
    await desk.queued()
    await desk.task("Later", 30)
    assert await desk.queued() == 0
    await desk.change("Later", estimate_min=None)

    shown = await ask(desk)
    desk.now += timedelta(minutes=5)
    kept = await keep(desk, shown)

    assert (kept.kind, kept.status) == (PlanRunKind.REPLAN, PlanRunStatus.PLANNED), kept.refusal
    assert await planned(desk) == shown_in(kept) == shown_in(shown)
    assert await desk.matches()
    assert await has_plan(desk)

    assert kept.change_set_id is not None
    assert (await desk.desk.undo(kept.change_set_id)).status_code == 200
    assert (await desk.blocks(), desk.events(), await has_plan(desk)) == ({}, {}, False)


async def test_a_replan_that_places_nothing_is_no_plan_yet(desk: PlanningDesk) -> None:
    await desk.task("Think", None)
    empty = await desk.replan()
    assert (empty.status, empty.change_set_id) == (PlanRunStatus.PLANNED, None)
    assert not await has_plan(desk)

    # Its change set only says that a due date is at risk
    await desk.task("Too long", 100 * 60, due=date(2027, 1, 4))
    flagged = await desk.replan()
    assert flagged.change_set_id is not None
    assert await desk.blocks() == {}
    assert not await has_plan(desk)


@pytest.mark.parametrize("changed", ["calendar", "task", "too late"])
async def test_a_plan_that_no_longer_holds_is_made_again_and_shown(desk: PlanningDesk, changed: str) -> None:
    await desk.task("Outline", 60)
    first = await ask(desk)
    start, end = shown_in(first)["Outline"]
    if changed == "calendar":
        desk.busy("Call", start, end)
    elif changed == "task":
        await desk.change("Outline", estimate_min=90)
    else:
        desk.now = start

    second = await keep(desk, first)

    assert (second.kind, second.status) == (PlanRunKind.PREVIEW, PlanRunStatus.PLANNED), second.refusal
    assert shown_in(second)["Outline"] != (start, end)
    assert (await desk.blocks(), desk.events()) == ({}, {})

    kept = await keep(desk, second)
    assert kept.kind is PlanRunKind.REPLAN
    assert await planned(desk) == shown_in(second)


async def test_with_no_task_or_no_calendar_it_says_so(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path
) -> None:
    async with calendar_desk(settings, database, user_id, tmp_path) as calendars:

        async def refusal() -> tuple[int, str]:
            answer = await calendars.copy.jess.write("/api/plan/first")
            return answer.status_code, answer.json()["error"]

        assert await refusal() == (409, "no_jess_calendar")
        await calendars.set_up()
        assert await refusal() == (409, "nothing_to_plan")
