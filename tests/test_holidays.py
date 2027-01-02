"""Public holidays as days off work (features §7b, D209): a calendar of them, a holiday for every year, or one date."""

from collections.abc import AsyncIterator
from datetime import date
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.series import clock
from jess.commands.spaces import RenameSpace
from jess.commands.time_off.holidays import read_holidays
from jess.db.database import Database
from jess.settings import JessSettings
from jess.tools.executor import call_tool
from tests.agent_run import agent_run
from tests.calendar_copy import HOLIDAYS, NOW
from tests.conftest import write_headers
from tests.fake_calendar import event
from tests.planning_desk import BRUSSELS, PlanningDesk, at, planning_desk

CHRISTMAS, BOXING = date(2026, 12, 25), date(2026, 12, 26)


def holiday(name: str, first: str, after: str) -> dict[str, Any]:
    return event(f"{name} {first}", first, after, summary=name, transparency="transparent")


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[PlanningDesk]:
    """Work, with three holidays from tomorrow on, and the first of them again."""
    monkeypatch.setattr(clock, "now", lambda: NOW)
    async with planning_desk(settings, database, user_id, tmp_path) as desk:
        await desk.run(RenameSpace(space_id=desk.api.space, name="Work"))
        # Nothing fits today
        desk.busy("Course", at(24, 11), at(24, 18))
        desk.desk.google.events.put(
            HOLIDAYS,
            holiday("Christmas Day", "2026-12-25", "2026-12-26"),
            holiday("Boxing Day", "2026-12-26", "2026-12-27"),
            holiday("New Year", "2027-01-01", "2027-01-02"),
            # As next year's, near enough to be in the copy
            holiday("Christmas Day", "2027-02-25", "2027-02-26"),
        )
        await desk.desk.copy.sync(desk.now)
        yield desk


async def say(desk: PlanningDesk, path: str, **body: Any) -> Any:  # noqa: ANN401
    """The change set."""
    said = await desk.api.api.put(f"/api/time-off/holidays/{path}", headers=write_headers(), json=body)
    assert said.status_code == 200, said.text
    return said.json()["change_set_id"]


async def next_day(desk: PlanningDesk) -> int:
    """The day a new task gets: those planned already stay where they are."""
    title = f"Task {len(desk.ids)}"
    await desk.task(title, 60)
    await desk.replan()
    return (await desk.blocks())[title][0].astimezone(BRUSSELS).day


async def counted(desk: PlanningDesk) -> list[str]:
    async with desk.work.transaction() as session:
        return [each.name for each in await read_holidays(session, CHRISTMAS, date(2027, 12, 31))]


async def test_a_holiday_holds_no_work_until_it_is_left_out_by_name_for_every_year(desk: PlanningDesk) -> None:
    assert await next_day(desk) == 27
    assert await counted(desk) == ["Christmas Day", "Boxing Day", "New Year", "Christmas Day"]
    # The Week draws it in place of its event
    period = {"starts_at": at(25, 0).isoformat(), "ends_at": at(26, 0).isoformat()}
    [event_id] = [
        each["id"] for each in (await desk.api.api.get("/api/calendar/events", params=period)).json()["events"]
    ]
    [day] = (await desk.api.api.get("/api/plan/days", params={"first": "2026-12-25", "last": "2026-12-25"})).json()
    assert [each["event_ids"] for each in day["off"]] == [[event_id]]

    left_out = await say(desk, "names", calendar_id=HOLIDAYS, name="Christmas Day", left_out=True)
    assert await next_day(desk) == 25
    assert await counted(desk) == ["Boxing Day", "New Year"]
    [calendar] = (await desk.api.api.get("/api/time-off/holidays")).json()["calendars"]
    assert (calendar["calendar_id"], calendar["is_on"]) == (HOLIDAYS, True)
    assert calendar["holidays"][0] == {"name": "Christmas Day", "next_on": "2026-12-25", "left_out": True}

    assert (await desk.desk.undo(left_out)).status_code == 200
    assert (await counted(desk))[0] == "Christmas Day"
    await say(desk, "calendars", calendar_id=HOLIDAYS, is_on=False)
    assert await counted(desk) == []


async def test_i_work_on_a_holiday_leaves_out_that_date_alone(desk: PlanningDesk) -> None:
    async with agent_run(desk.work, desk.client) as held:
        worked = await call_tool(held, "holidays_work", {"day": str(BOXING)}, lambda: desk.now)
        assert worked.status == "done", worked.content
        refused = await call_tool(held, "holidays_work", {"day": "2026-12-28"}, lambda: desk.now)
        assert refused.status == "refused"
    assert await next_day(desk) == 26
    assert (await desk.api.api.get("/api/time-off/holidays")).json()["worked"] == [str(BOXING)]
    await say(desk, f"days/{BOXING}", works=False)
    assert await next_day(desk) == 27
