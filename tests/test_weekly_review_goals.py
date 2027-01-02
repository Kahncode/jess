"""Your goals in the weekly review (features §10): those of less than a year, and the numbers only you know."""

from collections.abc import AsyncIterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.goals.measuring import SetMeasure
from jess.commands.items.common import Preset
from jess.db.database import Database
from jess.settings import JessSettings
from tests.planning_desk import at, planning_desk
from tests.review_desk import ReviewDesk

FRIDAY = at(25, 16)


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[ReviewDesk]:
    async with planning_desk(settings, database, user_id, tmp_path) as plan:
        yield await ReviewDesk.set_up(plan, monkeypatch)


async def test_your_other_goals_come_at_their_rhythm_and_those_for_a_year_never(desk: ReviewDesk) -> None:
    plan = desk.plan
    await plan.task("Run 10 km", None, preset=Preset.GOAL, due=date(2027, 6, 30))
    await plan.task("Save", None, preset=Preset.GOAL, due=date(2027, 6, 30), review_rhythm="monthly")
    year: dict[str, Any] = {"time_box_start": date(2026, 1, 1), "time_box_end": date(2026, 12, 31)}
    await plan.task("Be fit", None, preset=Preset.GOAL, **year)
    quarter: dict[str, Any] = {"time_box_start": date(2026, 10, 1), "time_box_end": date(2026, 12, 31)}
    await plan.task("Swim", None, preset=Preset.OBJECTIVE, **quarter)

    came = []
    for week in range(5):
        await desk.comes(FRIDAY + timedelta(weeks=week))
        came.append([each["title"] for each in (await desk.read())["goals"]])
        await desk.send("done")
    assert came == [["Run 10 km", "Save"], ["Run 10 km"], ["Run 10 km"], ["Run 10 km"], ["Run 10 km", "Save"]]


async def test_a_number_asked_each_month_is_asked_once_a_month(desk: ReviewDesk) -> None:
    plan = desk.plan
    save = await plan.task("Save", None, preset=Preset.GOAL, due=date(2027, 6, 30))
    asked = {"name": "Saved", "start": 0, "target": 1000, "method": "asked", "asked_every": "monthly"}
    await plan.run(SetMeasure.model_validate({"item_id": save, **asked}))

    await desk.comes(FRIDAY)
    (question,) = (await desk.read())["loose_ends"]
    assert (question["about"], question["answers"]) == ("number", ["said", "wait"])
    await desk.send(f"questions/{question['id']}", {"answer": "said"}, status=422)
    said = await desk.send(f"questions/{question['id']}", {"answer": "said", "value": 200})
    assert said["value"]["loose_ends"][0]["goal"]["value"] == 200
    readings = (await plan.api.api.get(f"/api/goals/{save}")).json()["readings"]
    assert [(each["value"], each["source"]) for each in readings] == [(200, "you")]
    await desk.undo(said)
    assert (await plan.api.api.get(f"/api/goals/{save}")).json()["readings"] == []
    # Not answered either, it was asked
    await desk.send("done")

    times = []
    for week in range(1, 5):
        await desk.comes(FRIDAY + timedelta(weeks=week))
        times.append(len((await desk.read())["loose_ends"]))
        await desk.send("done")
    assert times == [0, 0, 0, 1]
