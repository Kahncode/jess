"""What the Week shows of the plan (features §7, §19b): a block's place, the days' time, what was displaced, a trip's ways."""

from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
import pytest

from jess.commands.items.links import Link, LinkKind
from jess.commands.scheduling.windows import AddWindow
from jess.commands.series import clock
from jess.commands.travel.rules import TravelMode
from jess.db.database import Database
from jess.settings import JessSettings
from tests.calendar_copy import NOW
from tests.fake_calendar import ME
from tests.planning_desk import BRUSSELS, PlanningDesk, at, planning_desk
from tests.traveller import Traveller, traveller

HOUR = timedelta(hours=1)


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[PlanningDesk]:
    monkeypatch.setattr(clock, "now", lambda: NOW)
    async with planning_desk(settings, database, user_id, tmp_path) as desk:
        desk.busy("Call", at(24, 11), at(24, 12))
        yield desk


async def read(desk: PlanningDesk, path: str, **asked: str) -> Any:  # noqa: ANN401
    answer = await desk.api.api.get(f"/api{path}", params=asked)
    assert answer.status_code == 200, answer.text
    return answer.json()


def times(when: dict[str, str]) -> tuple[datetime, datetime]:
    return datetime.fromisoformat(when["starts_at"]), datetime.fromisoformat(when["ends_at"])


async def test_a_block_says_why_it_is_there_and_where_else_it_fits(desk: PlanningDesk) -> None:
    await desk.task("Outline", 60, due=at(26, 0).date())
    await desk.task("Slides", 60)
    await desk.task("Quote", 60)
    await desk.run(Link(kind=LinkKind.BLOCKS, from_item_id=desk.ids["Outline"], to_item_id=desk.ids["Slides"]))
    await desk.replan()
    await desk.move("Slides", at(26, 12), at(26, 13))
    before, writes = await desk.blocks(), len(desk.desk.google.writes)

    place = await read(desk, f"/blocks/{(await desk.block('Outline')).id}/place")

    assert (place["why"], place["late"], place["after"]) == ("due", False, [])
    [needs] = place["needed_by"]
    assert (needs["title"], datetime.fromisoformat(needs["starts_at"])) == ("Slides", before["Slides"][0])
    fits = [times(each) for each in place["fits"]]
    assert len(fits) == 3
    taken = [(start, end) for start, end, _ in before.values()]
    for start, end in fits:
        assert end - start == HOUR
        # Free, in your hours, before what waits for it
        assert all(end <= other or start >= until for other, until in taken)
        assert at(start.day, 9) <= start.astimezone(BRUSSELS)
        assert end.astimezone(BRUSSELS) <= at(start.day, 18)
        assert end <= before["Slides"][0]
    # On different days when that is possible
    quote = await read(desk, f"/blocks/{(await desk.block('Quote')).id}/place")
    days = [times(each)[0].astimezone(BRUSSELS).date() for each in quote["fits"]]
    assert len(set(days)) == 3
    assert days == sorted(days)
    assert (await desk.blocks(), len(desk.desk.google.writes)) == (before, writes)

    # Moved, it isn't there for the plan's reason any more. Nor is a time offered while a calendar can't be read
    await desk.move("Quote", *times(quote["fits"][0]))
    desk.desk.copy.jess.google.writes.events.refuses[ME] = (403, {})
    await desk.desk.copy.sync(desk.now)
    quote = await read(desk, f"/blocks/{(await desk.block('Quote')).id}/place")
    assert (quote["why"], quote["fits"]) == (None, [])


async def test_a_day_has_its_windows_and_the_time_left_over_both_clock_changes(desk: PlanningDesk) -> None:
    weekly = [{"day": 6, "starts": "01:00", "ends": "05:00"}]
    await desk.run(AddWindow.model_validate({"name": "Night", "hours": {"weekly": weekly}}))
    await desk.desk.copy.sync(desk.now)

    async def night(day: str) -> tuple[timedelta, int]:
        [found] = await read(desk, "/plan/days", first=day, last=day)
        window = next(each for each in found["windows"] if each["name"] == "Night")
        starts_at, ends_at = times(window)
        return ends_at - starts_at, found["spare_minutes"] - 9 * 60

    # The clocks go forward, then back
    assert await night("2027-03-28") == (3 * HOUR, 3 * 60)
    assert await night("2027-10-31") == (5 * HOUR, 5 * 60)

    # A day's limit counts what is planned and the meetings; a day that is over has none
    await desk.api.write("/api/rules", {"parameters": {"kind": "limit_day", "minutes": 180}, "applies_to": {}})
    await desk.task("Quote", 60)
    desk.busy("Review", at(26, 10), at(26, 11))
    await desk.replan()
    await desk.move("Quote", at(26, 14), at(26, 15))
    days = await read(desk, "/plan/days", first="2026-12-23", last="2026-12-26")
    assert [each["spare_minutes"] for each in days] == [None, 120, 180, 60]

    # One for a day of a week alone says nothing of the same day a week later
    friday = {"kind": "limit_day", "minutes": 60, "days": [4], "week": "2026-12-21"}
    await desk.api.write("/api/rules", {"parameters": friday, "applies_to": {}})
    days = await read(desk, "/plan/days", first="2026-12-24", last="2027-01-01")
    assert [days[index]["spare_minutes"] for index in (0, 1, 8)] == [120, 60, 180]


async def test_a_block_an_appointment_displaced_is_told_until_it_is_undone(desk: PlanningDesk) -> None:
    await desk.task("Slides", 60)
    await desk.replan()
    starts_at, ends_at, _ = (await desk.blocks())["Slides"]
    # A new task placed since is nothing displaced
    await desk.task("Quote", 60)
    await desk.keep()
    assert (await read(desk, "/plan"))["displaced"] == []

    desk.busy("Call with Marta", starts_at, ends_at)
    await desk.poll()
    await desk.keep()

    [displaced] = (await read(desk, "/plan"))["displaced"]
    assert displaced["by"] == ["Call with Marta"]
    [block] = displaced["blocks"]
    now = (await desk.blocks())["Slides"]
    assert (block["title"], times(block["was"]), times(block["now"])) == ("Slides", (starts_at, ends_at), now[:2])

    assert (await desk.desk.undo(UUID(displaced["change_set_id"]))).status_code == 200
    assert (await read(desk, "/plan"))["displaced"] == []


async def test_the_plan_counts_what_waits_for_a_time_and_says_when_it_was_undone(desk: PlanningDesk) -> None:
    await desk.task("Slides", 60)
    await desk.task("No length yet", None)
    assert (await read(desk, "/plan"))["to_plan"] == 1
    done = await desk.replan()
    plan = await read(desk, "/plan")
    assert (plan["to_plan"], plan["last"]["undone"]) == (0, False)
    assert done.change_set_id is not None
    await desk.desk.undo(done.change_set_id)
    plan = await read(desk, "/plan")
    assert (plan["to_plan"], plan["last"]["undone"]) == (1, True)


async def test_a_move_google_refuses_changes_nothing(desk: PlanningDesk) -> None:
    await desk.task("Slides", 60)
    await desk.replan()
    before = await desk.blocks()
    desk.desk.google.before = lambda _: httpx2.Response(403, json={"error": {"code": 403}})
    to = {"starts_at": at(26, 14).isoformat(), "ends_at": at(26, 15).isoformat()}
    refused = await desk.api.write(f"/api/blocks/{(await desk.block('Slides')).id}/move", to)
    assert (refused.status_code, refused.json()["error"]) == (409, "calendar_write_failed")
    assert await desk.blocks() == before


@pytest.fixture
async def you(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Traveller]:
    monkeypatch.setattr(clock, "now", lambda: NOW)
    async with traveller(settings, database, user_id, tmp_path, monkeypatch) as you:
        monkeypatch.setattr("jess.api.travel.KNOWN", you.known)
        yield you


async def test_a_trip_has_how_long_each_way_takes_and_what_is_not_known(you: Traveller) -> None:
    you.meet("Checkup", at(25, 14))
    await you.sync()
    there, back = sorted(await you.rows(), key=lambda row: row.at)
    you.maps.routes.lasts["TRANSIT"] = None

    ways = await read(you.planning, f"/travel/{there.id}/ways")

    assert [each["mode"] for each in ways] == ["bike", "transit", "taxi", "walking"]
    bike, transit, _, walking = ways
    assert (bike["minutes"], bike["buffer_minutes"]) == (10, 5)
    assert datetime.fromisoformat(bike["leaves_at"]) == there.starts_at
    assert (transit["minutes"], transit["why"]) == (None, "no_route")
    # What it says is what choosing it does
    await you.change(there.id, TravelMode.WALKING)
    assert datetime.fromisoformat(walking["leaves_at"]) == min(r.starts_at for r in await you.rows() if r.starts_at)
    [_, _, _, home] = await read(you.planning, f"/travel/{back.id}/ways")
    assert datetime.fromisoformat(home["leaves_at"]) == at(25, 15)

    you.edit("Checkup", at(24, 10), minutes=30)
    await you.planning.desk.copy.sync(you.planning.now)
    over = await you.planning.api.api.get(f"/api/travel/{there.id}/ways")
    assert (over.status_code, over.json()["error"]) == (409, "trip_over")
