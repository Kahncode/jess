"""What a trip moves (features §7b, tech §3.10): what follows you, in one change set, never twice, and nothing else."""

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from jess.commands.reminders.commands import AddReminder
from jess.commands.reminders.views import At, BeforeDue
from jess.commands.series.commands import OnSchedule, SetRepeat
from jess.commands.series.engine import ZoneMode
from jess.commands.series.rules import comes_at
from jess.commands.trips.commands import AddTrip
from jess.commands.zones import current_zone
from jess.db.database import Database
from jess.settings import JessSettings
from tests.briefing_desk import BriefingDesk
from tests.conftest import ScratchDatabase
from tests.planning_desk import BRUSSELS, at, planning_desk

LISBON, NEW_YORK = ZoneInfo("Europe/Lisbon"), ZoneInfo("America/New_York")
FRIDAY = date(2026, 12, 25)


@pytest.fixture
async def desk(  # noqa: PLR0913, PLR0917 - what a desk is made of
    settings: JessSettings,
    database: Database,
    migrated_database: ScratchDatabase,
    user_id: UUID,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[BriefingDesk]:
    """Thursday 24/12, 11:00 in Brussels."""
    async with planning_desk(settings, database, user_id, tmp_path) as plan:
        yield BriefingDesk(plan, settings, migrated_database, monkeypatch)


async def wakes(desk: BriefingDesk) -> dict[str, datetime]:
    """When each comes next: your routine, each repeating task, each reminder."""
    query = """
        SELECT coalesce(r.name, i.title, j.title) AS name, w.due_at FROM wakes w
        LEFT JOIN routines r ON r.id = w.routine_id
        LEFT JOIN occurrences o ON o.id = w.occurrence_id LEFT JOIN series s ON s.id = o.series_id
        LEFT JOIN items i ON i.id = s.item_id
        LEFT JOIN reminders n ON n.id = w.reminder_id LEFT JOIN items j ON j.id = n.item_id
        WHERE r.id IS NULL OR r.name LIKE 'routines.r%' ORDER BY w.due_at DESC
    """
    async with desk.plan.work.transaction() as session:
        return {row.name: row.due_at for row in await session.execute(text(query))}


async def go(desk: BriefingDesk, zone: ZoneInfo, starts_at: datetime, ends_at: datetime | None) -> None:
    await desk.plan.run(AddTrip(place="There", time_zone=zone.key, starts_at=starts_at, ends_at=ends_at))


async def test_what_follows_you_moves_with_the_trip_and_the_rest_stays(desk: BriefingDesk) -> None:
    # The worker turns a routine on by the real clock, so the day is one to come
    desk.plan.now = datetime.now(UTC)
    day = (desk.plan.now + timedelta(days=3)).date()

    def then(hour: int, zone: ZoneInfo = BRUSSELS) -> datetime:
        return datetime.combine(day, time(hour), zone)

    weekly: dict[str, Any] = {"kind": "at_time", "at": "07:00:00", "days": [day.weekday()]}
    part = {"part": {"type": "built_in", "kind": "brief.day", "settings": {}}}
    made = await desk.write("POST", "/routines", {"name": "My brief", "schedule": weekly, "parts": [part]})
    brief = made["value"]
    for title, hour, zone in (("Pills", 8, None), ("Call at home", 10, BRUSSELS.key)):
        mode = ZoneMode.FIXED if zone else ZoneMode.FOLLOWS_ME
        daily = OnSchedule(rule="FREQ=DAILY", starts_on=day, times=[time(hour)], zone_mode=mode, time_zone=zone)
        await desk.plan.run(SetRepeat(item_id=await desk.plan.task(title), repeat=daily))
    due = await desk.plan.task("Due the day after", due=day + timedelta(days=1))
    await desk.plan.run(AddReminder(item_id=due, when=BeforeDue(days_before=1, at=time(9))))
    await desk.plan.run(AddReminder(item_id=await desk.plan.task("At a moment"), when=At(at=then(15))))
    # It goes on with its first run
    await desk.write("POST", f"/automations/routines/{brief['runs_as']}/run-now")
    await desk.come(desk.plan.now)
    runs = len(await desk.runs(brief))
    follows = {brief["runs_as"]: 7, "Pills": 8, "Due the day after": 9}
    stays = {"Call at home": then(10), "At a moment": then(15)}
    assert await wakes(desk) == {name: then(hour) for name, hour in follows.items()} | stays

    await go(desk, LISBON, desk.plan.now + timedelta(hours=1), None)
    assert await wakes(desk) == {name: then(hour, LISBON) for name, hour in follows.items()} | stays

    # It comes at seven there, once
    await desk.come(then(7))
    assert len(await desk.runs(brief)) == runs
    for _ in range(2):
        await desk.come(then(7, LISBON))
    assert len(await desk.runs(brief)) == runs + 1


async def test_undo_puts_back_the_trip_and_all_it_moved(desk: BriefingDesk) -> None:
    daily = OnSchedule(rule="FREQ=DAILY", starts_on=FRIDAY, times=[time(8)])
    await desk.plan.run(SetRepeat(item_id=await desk.plan.task("Pills"), repeat=daily))
    before = await wakes(desk)
    await go(desk, LISBON, at(24, 15), at(28, 20))
    assert await wakes(desk) != before
    async with desk.plan.work.transaction() as session:
        query = text("SELECT id FROM change_sets WHERE command = 'trips.add'")
        change_set = (await session.execute(query)).scalar_one()
    await desk.write("POST", f"/activity/{change_set}/undo")
    assert await wakes(desk) == before


async def test_a_reminder_that_came_before_you_flew_west_never_comes_again(desk: BriefingDesk) -> None:
    due = await desk.plan.task("Due on Friday", due=FRIDAY)
    await desk.plan.run(AddReminder(item_id=due, when=BeforeDue(days_before=0, at=time(9))))
    await desk.come(at(25, 9))
    assert await wakes(desk) == {}
    # Nine in the morning is still to come there
    await go(desk, NEW_YORK, at(25, 10), at(28, 20))
    assert await wakes(desk) == {}


async def test_the_database_reads_the_same_clock(desk: BriefingDesk) -> None:
    await go(desk, LISBON, at(24, 15), at(26, 20))
    await go(desk, ZoneInfo("Asia/Tokyo"), at(26, 8), at(27, 8))
    await go(desk, NEW_YORK, at(27, 20), at(29, 20))
    times = [datetime.combine(date(2026, 12, 24), time()) + number * timedelta(minutes=45) for number in range(220)]
    async with desk.plan.work.transaction() as session:
        zone = await current_zone(session)
        found = await session.execute(
            text(
                "SELECT jess_your_moment(each), jess_your_day(jess_your_moment(each))"
                " FROM unnest(cast(:times AS timestamp[])) WITH ORDINALITY AS of(each, n) ORDER BY n"
            ),
            {"times": times},
        )
        theirs = [tuple(each) for each in found]
    ours = [comes_at(each.date(), each.time(), zone) for each in times]
    assert theirs == [(each, each.astimezone(zone).date()) for each in ours]


async def test_a_device_in_another_time_zone_asks_once_and_home_stays_until_the_answer(desk: BriefingDesk) -> None:
    async def report(zone: str) -> None:
        await desk.write("PUT", "/settings/device", {"locale": "en-GB", "time_zone": zone})

    async def now_there() -> float:
        """How far your clock is from UTC now, in hours."""
        async with desk.plan.work.transaction() as session:
            now = (await session.execute(text("SELECT now()"))).scalar_one()
            offset = now.astimezone(await current_zone(session)).utcoffset()
        assert offset is not None
        return offset.total_seconds() / 3600

    async def cards() -> list[dict[str, Any]]:
        inbox = await desk.read("/decisions")
        return [each for group in inbox.values() for each in group if each["kind"] == "trips.device"]

    await report(BRUSSELS.key)
    home = await now_there()
    for zone in ("Asia/Tokyo", "Asia/Tokyo"):
        await report(zone)
    (card,) = await cards()
    assert await now_there() == home

    said = {"version": card["version"], "answer": {"template": "choose", "option": "while_here"}}
    await desk.write("POST", f"/decisions/{card['id']}/answer", said)
    assert await now_there() == 9
    await report(BRUSSELS.key)
    assert (await now_there(), await cards()) == (home, [])
