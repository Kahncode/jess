"""Replanning (features §7; tech §2.3, §3.6, D79, D84): the calendars read, the week written as one, and its one undo."""

import asyncio
from collections.abc import AsyncIterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
import pytest
from sqlalchemy import text

from jess.commands.calendars.journal import CHECK_AFTER
from jess.commands.items.lifecycle import Drop
from jess.commands.planning import replanning
from jess.commands.planning.result import WayOutKind, WhyRefused
from jess.commands.planning.runs import PlanRunStatus
from jess.commands.planning.ways_out import MoveToNextWeek, next_week
from jess.commands.settings import ChangeSettings
from jess.db.database import Database
from jess.db.models import CalendarWrite, Item, PlannedBlock
from jess.settings import JessSettings
from jess.solver import Plan, Week, solve
from jess.worker.main import run_worker
from tests.fake_calendar import ME
from tests.planning_desk import PlanningDesk, at, planning_desk


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path
) -> AsyncIterator[PlanningDesk]:
    async with planning_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def test_the_week_is_planned_around_your_calendars_and_undone_as_one(desk: PlanningDesk) -> None:
    desk.busy("Dentist", at(24, 11), at(24, 17))
    away = {"eventType": "outOfOffice"}
    desk.busy("Away", at(25, 0), at(26, 0), **away)
    await desk.task("Outline", 60, due=date(2026, 12, 24))
    await desk.task("Quote", 90)

    planned = await desk.replan()

    assert planned.status is PlanRunStatus.PLANNED, planned.refusal
    assert planned.result is not None
    assert {each.title for each in planned.result.added} == {"Outline", "Quote"}
    assert (planned.result.moved, planned.result.did_not_fit) == ((), ())
    blocks = await desk.blocks()
    assert blocks["Outline"][:2] == (at(24, 17), at(24, 18))
    assert blocks["Quote"][0] >= at(26, 9)
    assert not any(start < at(26, 0) and end > at(25, 0) for start, end, _ in blocks.values())
    assert await desk.matches()

    assert planned.change_set_id is not None
    assert (await desk.desk.undo(planned.change_set_id)).status_code == 200
    assert (await desk.blocks(), desk.events()) == ({}, {})


async def test_planning_again_with_no_change_writes_nothing(desk: PlanningDesk) -> None:
    for number in range(4):
        await desk.task(f"Task {number}", 60 + 30 * number)
    await desk.replan()
    blocks, events = await desk.blocks(), desk.events()
    desk.desk.google.writes.clear()

    again = await desk.replan()

    assert again.status is PlanRunStatus.PLANNED
    assert again.change_set_id is None
    # Nor was it undone
    assert not again.undone
    assert (await desk.blocks(), desk.events(), desk.desk.google.writes) == (blocks, events, [])


async def test_a_block_that_moves_keeps_its_event_and_undo_puts_it_back(desk: PlanningDesk) -> None:
    # A block that starts now is under way, so it stays: this one is later
    desk.busy("Call", at(24, 11), at(24, 13))
    await desk.task("Outline", 60)
    await desk.replan()
    before, events = await desk.blocks(), desk.events()
    start, end, _ = before["Outline"]
    desk.busy("Meeting", start - timedelta(hours=1), end + timedelta(minutes=30))

    moved = await desk.replan()

    assert moved.result is not None
    [change] = moved.result.moved
    assert change.was is not None
    assert (change.was.starts_at, change.now.starts_at) == (start, (await desk.blocks())["Outline"][0])
    assert change.now.starts_at != start
    assert desk.events().keys() == events.keys()
    assert await desk.matches()

    assert moved.change_set_id is not None
    # Changed since: left alone, and so is the plan
    [event_id] = events
    after = desk.events()
    title = after[event_id][0]
    desk.desk.google.edit(desk.desk.jess, event_id, summary="My words")
    assert (await desk.desk.undo(moved.change_set_id)).json()["error"] == "changed_since"
    assert desk.events()[event_id] == ("My words", *after[event_id][1:])
    assert title == "Outline"


@pytest.mark.parametrize("unread", ["calendar", "account"])
async def test_nothing_is_planned_while_a_calendar_cant_be_read(desk: PlanningDesk, unread: str) -> None:
    await desk.task("Outline", 60)
    google = desk.desk.copy.jess.google
    google.writes.events.refuses[ME] = (403, {}) if unread == "calendar" else (503, {})
    desk.desk.google.writes.clear()

    refused = await desk.replan()

    assert refused.status is PlanRunStatus.REFUSED
    assert refused.refusal is not None
    assert refused.refusal.why is WhyRefused.CALENDAR_UNREAD
    assert ME in {each.calendar for each in refused.refusal.unread} | {each.account for each in refused.refusal.unread}
    assert (await desk.blocks(), desk.desk.google.writes) == ({}, [])
    shown = (await desk.api.api.get("/api/plan")).json()
    assert (shown["running"], shown["last"]["status"]) == (None, "refused")


class Stopped(BaseException):
    """Jess is stopped, as by a crash: nothing after it runs."""


@pytest.mark.parametrize("cut", [1, 2, 3])
@pytest.mark.parametrize("answered", [True, False])
async def test_a_plan_cut_short_at_any_write_leaves_no_block_jess_doesnt_know(
    desk: PlanningDesk, cut: int, *, answered: bool
) -> None:
    for number in range(3):
        await desk.task(f"Task {number}", 60)
    google = desk.desk.google
    google.writes.clear()

    def stop(number: int) -> None:
        if number == cut:
            raise Stopped

    if answered:
        google.after = stop
    else:
        google.before = stop
    with pytest.raises(BaseException):  # noqa: B017, PT011 - however the stop comes through
        await desk.replan()
    google.after = google.before = lambda _: None

    await desk.settle(desk.now + 2 * CHECK_AFTER)

    assert (await desk.blocks(), desk.events()) == ({}, {})
    assert not any(row.state == "open" for row in await desk.desk.rows(CalendarWrite))


async def test_a_write_google_refuses_takes_the_whole_plan_back(desk: PlanningDesk) -> None:
    for number in range(3):
        await desk.task(f"Task {number}", 60)
    google = desk.desk.google
    google.writes.clear()
    google.before = lambda number: httpx2.Response(403, json={"error": {"code": 403}}) if number == 3 else None

    refused = await desk.replan()

    assert refused.refusal is not None
    assert (refused.refusal.why, refused.refusal.left) == (WhyRefused.WRITE_FAILED, ())
    assert (await desk.blocks(), desk.events()) == ({}, {})


async def test_something_that_changes_while_it_plans_starts_it_over(
    desk: PlanningDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The solver runs with no transaction open, so anything may change meanwhile."""
    for title in ("Outline", "Quote"):
        await desk.task(title, 60)
    loop, plans = asyncio.get_running_loop(), []

    def solve_slowly(week: Week) -> Plan:
        plans.append(week)
        if len(plans) == 1:
            dropped = desk.run(Drop(item_id=desk.ids["Outline"]))
            asyncio.run_coroutine_threadsafe(dropped, loop).result(timeout=20)
        return solve(week)

    monkeypatch.setattr(replanning, "solve", solve_slowly)
    planned = await desk.replan()

    assert planned.status is PlanRunStatus.PLANNED
    assert ([len(week.tasks) for week in plans], (await desk.blocks()).keys()) == ([2, 1], {"Quote"})
    assert await desk.matches()


async def test_a_due_date_after_the_week_is_only_checked(desk: PlanningDesk) -> None:
    """Too long to be done by then: flagged on the task, until its due date changes."""
    await desk.task("Report", 10_000, due=date(2027, 1, 4), splittable=True)
    await desk.task("Call", 30, due=date(2027, 1, 4))

    planned = await desk.replan()

    assert planned.result is not None
    assert planned.result.due_at_risk == (desk.ids["Report"],)
    flagged = {row.title: row.due_at_risk for row in await desk.desk.rows(Item)}
    assert flagged == {"Report": True, "Call": False}
    assert all(row.starts_at < at(28, 0) for row in await desk.desk.rows(PlannedBlock))


async def test_a_task_moved_to_a_later_week_still_has_its_due_date_checked(desk: PlanningDesk) -> None:
    """Taking a way out removes no warning, and the time it needs then isn't free for the others."""
    desk.busy("Away", at(28, 0), at(29, 0))
    await desk.task("Planned before", 300, due=date(2026, 12, 28))
    await desk.replan()
    await desk.task("Too long", 10_000, due=date(2027, 1, 4), splittable=True)
    # From Tuesday to Monday there are 63 hours: enough for either of these, not for both
    await desk.task("First due", 3000, due=date(2027, 1, 3), splittable=True)
    await desk.task("Second due", 2000, due=date(2027, 1, 4), splittable=True)
    for item_id in desk.ids.values():
        await desk.run(MoveToNextWeek(item_id=item_id, week=date(2026, 12, 28)))

    planned = await desk.replan()

    assert planned.result is not None
    assert set(planned.result.due_at_risk) == {desk.ids["Too long"], desk.ids["Second due"]}
    flagged = {row.title for row in await desk.desk.rows(Item) if row.due_at_risk}
    assert flagged == {"Too long", "Second due"}


async def test_the_next_week_is_the_first_one_after_those_planned(desk: PlanningDesk) -> None:
    await desk.run(ChangeSettings(planning_weeks=2))
    desk.busy("Away", at(24, 0), at(24, 0) + timedelta(days=11))
    await desk.task("Outline", 60)
    planned = await desk.replan()
    assert planned.result is not None
    assert [each.title for each in planned.result.did_not_fit] == ["Outline"]

    async with desk.work.transaction() as session:
        week = await next_week(session, desk.now)
    await desk.run(MoveToNextWeek(item_id=desk.ids["Outline"], week=week))
    again = await desk.replan()

    assert week == date(2027, 1, 4)
    assert again.result is not None
    assert again.result.did_not_fit == ()


async def test_what_does_not_fit_is_listed_with_its_ways_out_until_you_take_one(desk: PlanningDesk) -> None:
    desk.busy("Away", at(24, 0), at(28, 0))
    await desk.task("Outline", 60)
    await desk.task("Think", None)
    # Moved to this week a week ago: that way out was for the last plan
    await desk.run(MoveToNextWeek(item_id=desk.ids["Outline"], week=date(2026, 12, 21)))

    planned = await desk.replan()

    assert planned.result is not None
    ways = {each.title: set(each.ways_out) for each in planned.result.did_not_fit}
    assert ways == {
        "Outline": {WayOutKind.NEXT_WEEK, WayOutKind.DROP},
        "Think": {WayOutKind.GIVE_LENGTH, WayOutKind.DROP},
    }
    assert len((await desk.api.api.get("/api/plan")).json()["did_not_fit"]) == 2
    moved = await desk.api.write(f"/api/plan/items/{desk.ids['Outline']}/next-week")
    left = (await desk.api.api.get("/api/plan")).json()["did_not_fit"]
    assert [each["title"] for each in left] == ["Think"]
    assert (await desk.desk.undo(UUID(moved.json()["change_set_id"]))).status_code == 200
    assert len((await desk.api.api.get("/api/plan")).json()["did_not_fit"]) == 2


async def test_one_run_at_a_time_and_one_cut_short_holds_nothing_back(
    desk: PlanningDesk, settings: JessSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def ask() -> dict[str, Any]:
        return (await desk.api.write("/api/plan/replan")).json()

    async def shown(run_id: str) -> str:
        return (await desk.api.api.get(f"/api/plan/runs/{run_id}")).json()["status"]

    first = await ask()
    assert (await ask())["id"] == first["id"]
    async with desk.work.transaction() as session:
        # Its worker is gone, as after a crash
        await session.execute(text("UPDATE procrastinate_jobs SET status = 'failed' WHERE task_name = 'plan.run'"))
    assert (await desk.api.api.get("/api/plan")).json()["running"] is None

    second = await ask()

    assert (await shown(first["id"]), await shown(second["id"])) == ("interrupted", "running")
    # The job of the first, started late, does nothing
    assert (await desk.carry_out(UUID(first["id"]))).status is PlanRunStatus.INTERRUPTED
    # The worker runs the second, for the user who asked. It reaches no `secrets` here, so no calendar
    monkeypatch.setattr(replanning, "get_settings", lambda: settings)
    await run_worker(settings, wait=False, install_signal_handlers=False)
    ended = (await desk.api.api.get("/api/plan")).json()["last"]
    assert (ended["id"], ended["refusal"]["why"]) == (second["id"], "calendar_unread")
