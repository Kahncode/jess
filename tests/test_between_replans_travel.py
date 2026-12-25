"""Between two replans, with places to go to (features §7; tech §3.6, §3.7): trips are taken time, and push nothing."""

from collections.abc import AsyncIterator
from datetime import date, datetime
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands.series import clock
from jess.db.database import Database
from jess.settings import JessSettings
from tests.calendar_copy import NOW
from tests.planning_desk import at
from tests.traveller import BIKE, Traveller, around, traveller


@pytest.fixture
async def you(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Traveller]:
    monkeypatch.setattr(clock, "now", lambda: NOW)
    async with traveller(settings, database, user_id, tmp_path, monkeypatch) as you:
        yield you


def apart(one: tuple[datetime, datetime], other: tuple[datetime, datetime]) -> bool:
    return one[1] <= other[0] or other[1] <= one[0]


async def test_a_new_task_stays_clear_of_the_trips_there_are(you: Traveller) -> None:
    desk = you.planning
    you.meet("Checkup", at(24, 12))
    await desk.task("Visit", 60, due=date(2026, 12, 24))
    await you.place("Visit", 50.88)
    await desk.replan()
    await you.follow()
    visit = (await desk.blocks())["Visit"]

    # Each fits only between the trips, or right beside them
    for number in range(4):
        await desk.task(f"Quote {number}", 45, due=date(2026, 12, 27))
        assert await desk.keep()

    blocks = await desk.blocks()
    assert blocks.keys() == {"Visit", *(f"Quote {number}" for number in range(4))}
    assert blocks["Visit"] == visit
    trips = [(start, end) for _, start, end in around(at(24, 12))]
    trips += [(visit[0] - BIKE, visit[0]), (visit[1], visit[1] + BIKE)]
    placed = [(start, end) for title, (start, end, _) in blocks.items() if title != "Visit"]
    assert all(apart(one, trip) for one in placed for trip in trips)


async def test_a_trip_alone_moves_no_block_and_a_displaced_one_brings_its_own(you: Traveller) -> None:
    desk = you.planning
    await desk.task("Visit", 60)
    await you.place("Visit", 50.88)
    await desk.task("Outline", 60)
    await desk.replan()
    before = await desk.blocks()
    start, end, _ = before["Outline"]
    # Right after the block, so that only the way there is on it
    you.meet("Checkup", end)
    await desk.keep(daily=True)
    unchanged = (await desk.blocks())["Outline"]
    assert unchanged == (start, end, False)
    assert await desk.cards() == []

    there = (await desk.blocks())["Visit"]
    desk.busy("On it", there[0], there[1])
    assert await desk.keep()

    after = await desk.blocks()
    assert after["Outline"] == unchanged
    moved = after["Visit"][0] - BIKE, after["Visit"][1] + BIKE
    taken = [(there[0], there[1]), (start, end), (end, end + (end - start))]
    assert after["Visit"] != there
    assert all(apart(moved, each) for each in taken)
