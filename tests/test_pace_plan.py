"""What was learned in a plan: from the time a task took to the next week's blocks (tech §3.8, §3.9; D201, D202)."""

from collections import Counter
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import psycopg
import pytest
from sqlalchemy import insert

from jess.commands.briefing.asking import SayHowLong
from jess.commands.items.common import Mode, Took
from jess.commands.items.lifecycle import Complete
from jess.commands.pace import learning
from jess.commands.planning.ways_out import MoveToNextWeek
from jess.commands.scheduling.kinds import LimitDayRule
from jess.commands.scheduling.rules import AddRule
from jess.commands.series import clock
from jess.commands.time_off.adding import RecordTimeOff
from jess.db.calendar_models import CalendarEventRow
from jess.db.database import Database
from jess.db.pace_models import BlockChange, DayTime, FinishedTask, LearnedCapacity
from jess.settings import JessSettings
from tests.databases import ScratchDatabase, libpq
from tests.fake_calendar import ME
from tests.planning_desk import PlanningDesk, a_trip, at, planning_desk


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[PlanningDesk]:
    async with planning_desk(settings, database, user_id, tmp_path) as desk:
        monkeypatch.setattr(clock, "now", lambda: desk.now)
        await desk.run(AddRule(parameters=LimitDayRule(minutes=480)))
        yield desk


async def night(desk: PlanningDesk, now: datetime) -> None:
    desk.now = now
    async with desk.work.transaction() as session:
        await learning.learn(session, now)


async def learned(desk: PlanningDesk) -> dict[str, Any]:
    return (await desk.api.api.get("/api/plan/learned")).json()


async def finish(desk: PlanningDesk, kept: ScratchDatabase, title: str, done_at: datetime) -> None:
    """Done then: a change takes the database's own clock, and its trigger lets no test write another."""
    desk.now = done_at
    await desk.run(Complete(item_id=desk.ids[title]))
    with psycopg.connect(libpq(kept.admin_url)) as connection:
        connection.execute("SET LOCAL session_replication_role = replica")
        connection.execute("UPDATE items SET done_at = %s WHERE id = %s", (done_at, desk.ids[title]))


def lasts(block: tuple[datetime, datetime, bool]) -> int:
    return int((block[1] - block[0]).total_seconds()) // 60


async def test_what_took_longer_makes_the_next_plan_longer_and_what_you_said_stays(
    desk: PlanningDesk, migrated_database: ScratchDatabase
) -> None:
    for title in ("One", "Two", "Three"):
        await desk.task(title, 60, mode=Mode.DEEP)
    await desk.replan()
    assert {lasts(each) for each in (await desk.blocks()).values()} == {60}
    for index, title in enumerate(("One", "Two", "Three")):
        starts_at = at(24, 12 + 2 * index)
        await desk.move(title, starts_at, starts_at + timedelta(minutes=90))
        await finish(desk, migrated_database, title, starts_at + timedelta(minutes=90))
    await desk.run(SayHowLong(item_id=desk.ids["Three"], took=Took.ABOUT_RIGHT))
    await night(desk, at(25, 4))

    kept = {row.item_id: row for row in await desk.desk.rows(FinishedTask)}
    one, three = kept[desk.ids["One"]], kept[desk.ids["Three"]]
    assert (one.said_min, one.planned_min, one.spent_min, one.resized, one.took) == (60, 90, 90, 1, None)
    assert three.took == Took.ABOUT_RIGHT
    await desk.task("Next", 60, mode=Mode.DEEP)
    await desk.task("Yours", 60, mode=Mode.DEEP)
    await desk.replan()
    assert lasts((await desk.blocks())["Next"]) == 70
    # A block you gave a length keeps it
    await desk.move("Yours", at(26, 9), at(26, 9, 45))
    await desk.replan()
    assert lasts((await desk.blocks())["Yours"]) == 45
    shown = (await desk.api.api.get(f"/api/items/{desk.ids['Next']}")).json()
    assert (shown["estimate_min"], shown["planned_min"]) == (60, 70)
    deep = next(each for each in (await learned(desk))["lengths"] if each["mode"] == "deep")
    assert (deep["of"], deep["tasks"]) == ("mode", 3)
    assert 1.1 < deep["ratio"] < 1.2

    # What was done on a trip says nothing of a usual day
    await desk.run(a_trip(at(24, 9), at(25, 20)))
    await night(desk, at(26, 4))
    assert [(each["ratio"], each["tasks"]) for each in (await learned(desk))["lengths"]] == [(1, 0)]


async def test_a_time_an_event_took_isnt_your_slip(desk: PlanningDesk) -> None:
    await desk.task("Bank", 60)
    await desk.replan()
    starts_at, ends_at, _ = (await desk.blocks())["Bank"]
    desk.busy("Urgent", starts_at, ends_at)
    await desk.desk.copy.sync(desk.now)
    desk.now = at(24, 18)
    await desk.keep(slipped=True)
    await night(desk, at(25, 4))
    days = {row.what: row.minutes for row in await desk.desk.rows(DayTime) if row.day == date(2026, 12, 24)}
    assert days == {"event": 60, "meetings": 60}
    assert (await learned(desk))["usual_day"]["minutes"] == 480

    desk.now = at(25, 18)
    await desk.keep(slipped=True)
    await night(desk, at(26, 4))
    usual = (await learned(desk))["usual_day"]
    assert (usual["days"], usual["minutes"] < 480) == (1, True)


async def test_an_ordinary_event_that_is_time_off_is_no_meeting(desk: PlanningDesk) -> None:
    desk.busy("Call", at(24, 9), at(24, 10))
    desk.busy("Ski week", at(24, 0), at(25, 0))
    await desk.desk.copy.sync(desk.now)
    (ski,) = [each for each in await desk.desk.rows(CalendarEventRow) if each.title == "Ski week"]
    off = {"calendar_id": ME, "event_id": ski.external_id, "space_id": desk.api.space}
    days = {"starts_at": at(24, 0), "ends_at": at(25, 0)}
    await desk.run(RecordTimeOff.model_validate({"effect_id": uuid7(), "summary": "Off"} | off | days))
    await night(desk, at(25, 4))
    meetings = {row.day: row.minutes for row in await desk.desk.rows(DayTime) if row.what == "meetings"}
    assert meetings[date(2026, 12, 24)] == 60


async def usually(desk: PlanningDesk, **learned: Any) -> None:  # noqa: ANN401
    async with desk.work.transaction() as session:
        row = {"id": uuid7(), "user_id": desk.desk.copy.user, "days": 9} | learned
        await session.execute(insert(LearnedCapacity).values(**row))


async def blocks_by_day(desk: PlanningDesk) -> Counter[int]:
    """How many blocks each day of December has."""
    return Counter(starts_at.day for starts_at, _, _ in (await desk.blocks()).values())


async def test_a_plan_fills_a_day_up_to_what_usually_gets_done_and_over_it_only_if_it_must(desk: PlanningDesk) -> None:
    await usually(desk, of="day", minutes=120)
    for index in range(4):
        await desk.task(f"Short {index}", 60)
    await desk.replan()
    assert sorted((await blocks_by_day(desk)).values()) == [2, 2]

    await desk.task("Long", 180, due=date(2026, 12, 25))
    planned = await desk.replan()
    assert planned.result is not None
    assert not planned.result.did_not_fit
    # It is no rule of yours, so none is said to be broken
    assert not planned.result.relaxed


async def test_a_weak_weekday_says_nothing_of_the_other_days(desk: PlanningDesk) -> None:
    await usually(desk, of="weekday", weekday=4, minutes=100)
    await usually(desk, of="mode", mode=Mode.DEEP, minutes=120)
    for index in range(7):
        await desk.task(f"Deep {index}", 60, mode=Mode.DEEP)
    # Both after the weeks planned, in one go: the first is over what a Friday holds, the second over your own limit
    await desk.task("Fits", 300, due=date(2027, 1, 4))
    await desk.task("Too long", 500, due=date(2027, 1, 4))
    for title in ("Fits", "Too long"):
        await desk.run(MoveToNextWeek(item_id=desk.ids[title], week=date(2026, 12, 28)))

    planned = await desk.replan()

    # Friday the 25th has its own limit, and the others that of deep work
    assert await blocks_by_day(desk) == {24: 2, 25: 1, 26: 2, 27: 2}
    assert planned.result is not None
    assert planned.result.due_at_risk == (desk.ids["Too long"],)


async def test_each_length_you_give_a_block_is_noted_and_undone_with_it(desk: PlanningDesk) -> None:
    await desk.task("Moved", 60)
    await desk.task("Split", 60, splittable=True)
    await desk.replan()
    await desk.move("Moved", at(25, 9), at(25, 10))
    split = await desk.move("Split", at(25, 11), at(25, 11, 30))
    [event_id] = [key for key, (title, _, _) in desk.events().items() if title == "Moved"]
    desk.move_in_google(event_id, at(25, 14), at(25, 16))
    await desk.sync()
    noted = [(row.kind, row.minutes_before, row.minutes_after) for row in await desk.desk.rows(BlockChange)]
    assert sorted(noted) == [("longer", 60, 120), ("moved", 60, 60), ("split", 60, 30)]
    assert (await desk.desk.undo(split)).status_code == 200
    assert {row.kind for row in await desk.desk.rows(BlockChange)} == {"longer", "moved"}


async def test_a_wrong_estimate_on_what_was_done_isnt_taken_for_doing_less(desk: PlanningDesk) -> None:
    item_id, mode = await desk.task("Old", 60), Mode.DEEP
    user = {"user_id": desk.desk.copy.user}
    days = [date(2026, 11, 2) + timedelta(days=each) for each in range(20)]
    of = user | {"item_id": item_id, "mode": mode}
    done = [of | {"day": day, "what": "done", "minutes": 60, "said_min": 60} for day in days for _ in range(3)]
    missed = [of | {"day": day, "what": "slipped", "minutes": 60, "said_min": None} for day in days]
    async with desk.work.transaction() as session:
        for rows in (done, missed):
            await session.execute(insert(DayTime), [{"id": uuid7()} | each for each in rows])
    await night(desk, desk.now)
    as_said = (await learned(desk))["usual_day"]["minutes"]

    counts = dict.fromkeys(("moved", "split", "slipped", "event_there"), 0) | {"resized": 1}
    took = {"said_min": 60, "planned_min": 120, "spent_min": 120} | counts
    finished = [
        of | took | {"day": day, "done_at": datetime(day.year, day.month, day.day, 17, tzinfo=UTC)} for day in days
    ]
    async with desk.work.transaction() as session:
        await session.execute(insert(FinishedTask), [{"id": uuid7()} | each for each in finished])
    await night(desk, desk.now)
    assert as_said < (await learned(desk))["usual_day"]["minutes"] <= 480


async def test_a_week_off_leaves_what_you_usually_get_done_as_it_was(desk: PlanningDesk) -> None:
    item_id = await desk.task("Old", 60)
    of = {"user_id": desk.desk.copy.user, "item_id": item_id, "mode": Mode.DEEP, "minutes": 60}
    usual = [
        of | {"day": date(2026, 11, 2) + timedelta(days=each), "what": "done", "said_min": 60} for each in range(28)
    ]
    off = [date(2026, 11, 30) + timedelta(days=each) for each in range(7)]
    said = {"calendar_id": ME, "event_id": "Away", "space_id": desk.api.space, "summary": "Off"}
    days = {"starts_on": off[0], "ends_on": off[-1] + timedelta(days=1)}
    await desk.run(RecordTimeOff.model_validate({"effect_id": uuid7()} | said | days))
    async with desk.work.transaction() as session:
        await session.execute(insert(DayTime), [{"id": uuid7()} | each for each in usual])
    await desk.desk.copy.sync(desk.now)
    await night(desk, at(8, 4))
    assert sorted(row.day for row in await desk.desk.rows(DayTime) if row.what == "off") == off
    before = (await learned(desk))["usual_day"]

    # What was planned then and slipped, which no later night writes anew
    slipped = [of | {"day": each, "what": "slipped"} for each in off for _ in range(3)]
    async with desk.work.transaction() as session:
        await session.execute(insert(DayTime), [{"id": uuid7()} | each for each in slipped])
    await night(desk, at(21, 4))
    assert (await learned(desk))["usual_day"]["minutes"] == before["minutes"]
