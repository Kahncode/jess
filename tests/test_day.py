"""One day, as Today shows it: what is in it by the clock of where you are, and what was finished in it."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import insert

from jess.commands import Actor
from jess.commands.layer import ChangeSetRow, recording
from jess.commands.scheduling.windows import AddWindow
from jess.db.database import Database
from jess.db.planning_models import PlannedBlock
from jess.db.user import require_user
from jess.settings import JessSettings
from tests.calendar_copy import Copy
from tests.conftest import write_headers
from tests.connected_jess import connected_jess
from tests.fake_calendar import ME, event
from tests.items import item, run

HOUR = timedelta(hours=1)


@pytest.fixture
async def copy(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Copy]:
    async with connected_jess(settings, database, user_id, tmp_path) as jess:
        yield await Copy.connect(jess, database, user_id)


async def day_of(copy: Copy, day: date, zone: str = "Europe/Brussels") -> dict[str, Any]:
    answer = await copy.jess.api.get(f"/api/days/{day.isoformat()}", params={"zone": zone})
    assert answer.status_code == 200, answer.text
    return answer.json()


async def plan(copy: Copy, title: str, *starts: datetime, task_id: UUID | None = None) -> UUID:
    """A task, new without its id, with an hour planned at each of these times."""
    async with copy.database.transaction(user_id=copy.user) as session:
        task_id = task_id or (await item(session, title, space_id=copy.jess.space)).id
        user_id = await require_user(session)
        async with recording(session, ChangeSetRow(actor=Actor.JESS, summary="Planned")):
            for at in starts:
                ids = {"id": uuid.uuid7(), "user_id": user_id, "item_id": task_id, "kind": "work"}
                await session.execute(insert(PlannedBlock).values(**ids, starts_at=at, ends_at=at + HOUR))
    return task_id


def noon_somewhere() -> tuple[str, date, datetime]:
    """A zone where it is about noon now, its day, and now: finishing is timed by the database's own clock."""
    now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    ahead = 12 - now.hour
    # The signs of these zones are the other way round
    return f"Etc/GMT{-ahead:+d}", now.date(), now


def shown(day: dict[str, Any]) -> list[tuple[str, bool]]:
    return [(each["title"], each["done"]) for each in day["tasks"]]


async def test_a_task_finished_early_stays_in_its_day_until_that_is_undone(copy: Copy) -> None:
    zone, today, now = noon_somewhere()
    await plan(copy, "Outline", now - 2 * HOUR)
    quote = await plan(copy, "Quote", now + 2 * HOUR)
    await plan(copy, "Another day", now + 48 * HOUR)
    before = await day_of(copy, today, zone)
    assert shown(before) == [("Outline", False), ("Quote", False)]

    finished = await copy.jess.write(f"/api/items/{quote}/complete", {})

    after = await day_of(copy, today, zone)
    assert shown(after) == [("Outline", False), ("Quote", True)]
    assert [each["starts_at"] for each in after["tasks"]] == [each["starts_at"] for each in before["tasks"]]
    assert after["tasks"][1]["finished_by"] == finished.json()["change_set_id"]
    undone = await copy.jess.write(f"/api/activity/{after['tasks'][1]['finished_by']}/undo")
    assert undone.status_code == 200, undone.text
    assert await day_of(copy, today, zone) == before


async def test_a_repeating_task_is_done_for_the_day_and_not_for_its_next_time(copy: Copy) -> None:
    zone, today, now = noon_somewhere()
    plants = await plan(copy, "Water the plants", now + HOUR, now - 2 * HOUR)
    repeat = {"kind": "schedule", "rule": "FREQ=DAILY", "starts_on": today.isoformat(), "if_missed": "still_needed"}
    set_up = await copy.jess.api.put(f"/api/items/{plants}/repeat", headers=write_headers(), json={"repeat": repeat})
    assert set_up.status_code == 200, set_up.text
    assert (await copy.jess.write(f"/api/items/{plants}/complete", {})).status_code == 200
    assert shown(await day_of(copy, today, zone)) == [("Water the plants", True), ("Water the plants", True)]

    # Planned again since, for its next time
    await plan(copy, "Water the plants", now + 5 * HOUR, task_id=plants)
    assert [done for _, done in shown(await day_of(copy, today, zone))] == [True, True, False]


async def test_a_task_added_to_a_day_is_in_that_day_alone_with_no_time(copy: Copy) -> None:
    body = {"title": "Call the bank", "space_id": str(copy.jess.space)}
    added = await copy.jess.write("/api/days/2027-01-04/tasks", body)

    assert added.status_code == 200, added.text
    # Where you are is another day than at home
    monday = await day_of(copy, date(2027, 1, 4), "Pacific/Auckland")
    assert [(each["title"], each["starts_at"], each["done"]) for each in monday["tasks"]] == [
        ("Call the bank", None, False)
    ]
    assert shown(await day_of(copy, date(2027, 1, 5), "Pacific/Auckland")) == []
    assert (await copy.jess.write(f"/api/activity/{added.json()['change_set_id']}/undo")).status_code == 200
    assert shown(await day_of(copy, date(2027, 1, 4))) == []


@pytest.mark.parametrize(
    ("day", "hours"),
    [(date(2027, 1, 12), 24), (date(2027, 3, 28), 23), (date(2027, 10, 31), 25)],
    ids=["usual", "clocks go forward", "clocks go back"],
)
async def test_a_day_is_from_midnight_to_midnight(copy: Copy, day: date, hours: int) -> None:
    before, after = day - timedelta(days=1), day + timedelta(days=1)
    google = copy.jess.google.events

    def add(name: str, first: tuple[date, str], last: tuple[date, str]) -> None:
        zone = {"timeZone": "Europe/Brussels"}
        times = [
            datetime.fromisoformat(f"{on}T{at}").replace(tzinfo=ZoneInfo("Europe/Brussels")).isoformat()
            for on, at in (first, last)
        ]
        google.put(ME, event(name, *times, **zone))

    add("Until midnight", (before, "22:00"), (day, "00:00"))
    add("Over midnight", (before, "23:00"), (day, "01:00"))
    add("Early", (day, "00:30"), (day, "01:00"))
    add("Into the next day", (day, "23:30"), (after, "00:30"))
    add("From midnight", (after, "00:00"), (after, "01:00"))
    await copy.sync()
    async with copy.database.transaction(user_id=copy.user) as session:
        always = [{"day": each, "starts": "00:00", "ends": "00:00"} for each in range(7)]
        await run(session, AddWindow.model_validate({"name": "Always", "hours": {"weekly": always}}))

    found = await day_of(copy, day)

    assert [each["title"] for each in found["events"]] == ["Over midnight", "Early", "Into the next day"]
    free = [datetime.fromisoformat(e["ends_at"]) - datetime.fromisoformat(e["starts_at"]) for e in found["free"]]
    # The hour from midnight is taken, and the last half hour
    assert sum(free, timedelta()) == timedelta(hours=hours) - 1.5 * HOUR


async def test_the_time_left_is_not_told_while_a_calendar_cannot_be_read(copy: Copy) -> None:
    async with copy.database.transaction(user_id=copy.user) as session:
        weekly = [{"day": each, "starts": "09:00", "ends": "18:00"} for each in range(7)]
        await run(session, AddWindow.model_validate({"name": "Day", "hours": {"weekly": weekly}}))
    await copy.sync()
    assert len((await day_of(copy, date(2027, 1, 12)))["free"]) == 1
    copy.jess.google.events.refuses[ME] = (500, {})
    await copy.sync()

    assert (await day_of(copy, date(2027, 1, 12)))["free"] is None
