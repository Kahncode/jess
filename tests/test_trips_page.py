"""A trip as its card and its page show it (features §7b, §19b): one trip told to the app, and changed by its days."""

from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.db.database import Database
from jess.settings import JessSettings
from tests.conftest import write_headers
from tests.mail_sorting_desk import sorting_mail
from tests.trips_desk import TripsDesk, trip


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[TripsDesk]:
    """Four nights in Lisbon, found in the calendar and not answered yet."""
    async with sorting_mail(settings, database, user_id, tmp_path, monkeypatch) as mail:
        desk = await TripsDesk(mail).start(monkeypatch)
        await desk.put("Flight to Lisbon", desk.at(10, 9), desk.at(10, 12))
        await desk.put("Flight to Paris", desk.at(14, 18), desk.at(14, 21))
        await desk.look(trip("Lisbon", "Europe/Lisbon", (desk.day(10), desk.day(14)), "goes", "returns"))
        yield desk


async def shown(desk: TripsDesk, path: str = "") -> dict[str, Any]:
    answer = await desk.mail.jess.api.get(f"/api/trips{path}")
    assert answer.status_code == 200, answer.text
    return answer.json()


async def test_the_card_tells_the_trip_and_your_yes_gives_each_day_its_time_zone(desk: TripsDesk) -> None:
    (card,) = await desk.mail.cards("trips.found")
    days = [desk.day(10).isoformat(), desk.day(14).isoformat()]
    beside = card["beside"]
    assert (beside["kind"], beside["home_zone"], beside["travel_days"]) == ("trip", "Europe/Paris", days)
    assert [each["part"] for each in beside["events"]] == ["goes", "returns"]
    assert (await shown(desk))["zones"] == []

    await desk.mail.answer(card, option="there")

    told = await shown(desk)
    zones = [(datetime.fromisoformat(each["starts_at"]), each["time_zone"]) for each in told["zones"]]
    assert zones == [(desk.at(10, 9), "Europe/Lisbon"), (desk.at(14, 21), "Europe/Paris")]
    (kept,) = told["trips"]
    page = await shown(desk, f"/{kept['id']}")
    assert (page["project"], page["travel_days"], page["waits"]) == ("Lisbon", days, [])


async def test_a_day_that_changes_keeps_its_time_and_the_address_can_go(desk: TripsDesk) -> None:
    (card,) = await desk.mail.cards("trips.found")
    await desk.mail.answer(card, option="there")
    ((kept,), api) = (await shown(desk))["trips"], desk.mail.jess.api
    address = {"base_address": "Rua do Exemplo 1"}
    later = {"last_day": (desk.day(14) + timedelta(days=2)).isoformat()}
    for body in (address | later, {"base_address": None, "home_time": True}):
        done = await api.patch(f"/api/trips/{kept['id']}", headers=write_headers(), json=body)
        assert done.status_code == 200, done.text
    (now,) = await desk.trips()
    assert (now["starts_at"], now["ends_at"]) == (desk.at(10, 9), desk.at(16, 21))
    assert (now["base_address"], now["home_time"]) == (None, True)

    gone = await api.delete(f"/api/trips/{kept['id']}", headers=write_headers())
    assert gone.status_code == 200, gone.text
    assert (await shown(desk))["trips"] == []
