"""Travel blocks as time passes (tech §3.7): past midnight, and once Google Maps answers again."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.travel.following import follow_travel
from jess.commands.travel.rules import TravelMode
from jess.db.database import Database
from jess.settings import JessSettings
from tests.planning_desk import at
from tests.traveller import OFFICE, Traveller, around, traveller


@pytest.fixture
async def you(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Traveller]:
    async with traveller(settings, database, user_id, tmp_path, monkeypatch) as you:
        yield you


async def test_the_way_home_stays_when_the_event_runs_past_midnight(you: Traveller) -> None:
    you.meet("Checkup", at(24, 22), minutes=180)
    await you.sync()
    assert you.travel() == around(at(24, 22), minutes=180)

    you.planning.now = at(25, 0, 10)
    await you.sync()
    assert you.travel() == around(at(24, 22), minutes=180)

    # It can still be changed, and still follows
    back = max(await you.rows(), key=lambda row: row.at)
    await you.change(back.id, TravelMode.WALKING)
    you.edit("Checkup", at(24, 22), minutes=240)
    await you.sync()
    assert you.travel()[1] == ("Travel on foot", at(25, 2), at(25, 2, 30))


@pytest.mark.parametrize("failing", ["home from the first", "out to the second"])
async def test_a_passing_failure_never_makes_the_trips_home_a_direct_one(
    you: Traveller, monkeypatch: pytest.MonkeyPatch, failing: str
) -> None:
    you.meet("Checkup", at(25, 10))
    you.meet("Review", at(25, 20), OFFICE)
    ends = {"home from the first": (50.87, 50.85), "out to the second": (50.85, 50.88)}[failing]
    answer = you.maps.routes.answer

    def failing_once(body: dict[str, Any], fields: str) -> dict[str, Any] | None:
        asked = tuple(body[end]["location"]["latLng"]["latitude"] for end in ("origin", "destination"))
        return None if asked == ends else answer(body, fields)

    with monkeypatch.context() as patched:
        patched.setattr(you.maps.routes, "answer", failing_once)
        await you.sync()
    assert you.travel() == [around(at(25, 10))[0], around(at(25, 20))[1]]

    await follow_travel(you.planning.work, you.planning.client, you.known, you.planning.now)
    assert you.travel() == [*around(at(25, 10)), *around(at(25, 20))]
