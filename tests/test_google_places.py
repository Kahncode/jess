"""
A place from Google Maps is its ID and your words, nothing else of Google's (features §3; tech §2.2, §5.1; D103).

What Google calls it, and where it is, are asked again by its ID. The real `secrets` service, and a fake Google beyond it.
"""

import json
import logging
import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from psycopg import sql
from structlog.testing import capture_logs

from jess.commands.places.memory import KEPT
from jess.commands.series import clock
from jess.db.database import Database
from jess.settings import JessSettings
from tests.conftest import ScratchDatabase, write_headers
from tests.fake_calendar import ME
from tests.fake_google.maps_api import MAPS_KEY
from tests.traveller import Traveller, traveller

NAME, STREET, LATITUDE = "Zephyr Example", "Quai Magnolia 7", 50.8734
WORDS = "the bike shop"
# Of the place, and of home
POSITIONS = {LATITUDE, 50.85, 4.35}


@pytest.fixture
async def you(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Traveller]:
    async with traveller(settings, database, user_id, tmp_path, monkeypatch) as you:
        monkeypatch.setattr(clock, "now", lambda: you.planning.now)
        monkeypatch.setattr("jess.api.travel.KNOWN", you.known)
        you.put("shop", NAME, STREET, LATITUDE)
        yield you


async def _read(you: Traveller, path: str, **asked: str) -> Any:  # noqa: ANN401
    answer = await you.planning.api.api.get(f"/api{path}", params=asked)
    assert answer.status_code == 200, answer.text
    return answer.json()


async def _pick(you: Traveller, title: str, ref: str = "shop") -> dict[str, Any]:
    chosen = {"source": "google", "ref": ref, "typed": WORDS, "lookup": str(uuid.uuid4())}
    path = f"/api/items/{you.planning.ids[title]}/place"
    done = await you.planning.api.api.put(path, headers=write_headers(), json=chosen)
    assert done.status_code == 200, done.text
    return done.json()


async def _now(you: Traveller, title: str) -> dict[str, str] | None:
    place = (await _read(you, f"/items/{you.planning.ids[title]}"))["place"]
    # Whatever Google says, the page opens on your words
    assert (place["name"], place["address"]) == (None, WORDS)
    return await _read(you, f"/places/{place['id']}/now")


def _values(value: object) -> Iterator[object]:
    if isinstance(value, dict | list):
        for each in value.values() if isinstance(value, dict) else value:
            yield from _values(each)
    else:
        yield value


def _is_time(value: str) -> bool:
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def _of_google(value: object) -> bool:
    """Google's words or a position. A time isn't one, whatever its seconds are."""
    if isinstance(value, str):
        said = [word for word in ("Zephyr", "Magnolia") if word in value]
        return bool(said) or (not _is_time(value) and any(str(each) in value for each in POSITIONS))
    return isinstance(value, float) and value in POSITIONS


def _stored(scratch: ScratchDatabase) -> dict[str, list[object]]:
    """Every value of every table, by table."""
    with scratch.owner_connection() as connection:
        connection.execute("SET row_security = off")
        tables = connection.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall()
        read = sql.SQL("SELECT to_jsonb(t) FROM {} t")
        rows = {name: connection.execute(read.format(sql.Identifier(name))).fetchall() for (name,) in tables}
    return {name: [value for (row,) in found for value in _values(row)] for name, found in rows.items()}


async def test_nothing_google_says_of_a_place_is_kept_anywhere(
    you: Traveller, migrated_database: ScratchDatabase, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    await you.planning.task("Fix the bike")
    with capture_logs() as events:
        picked = await _pick(you, "Fix the bike")
        assert (await you.planning.replan()).change_set_id is not None
        await you.follow()
        assert (await you.planning.api.write(f"/api/activity/{picked['change_set_id']}/undo")).status_code == 200
        await you.sync()
        assert await you.rows() == []
        await _pick(you, "Fix the bike")
        await you.sync()
        assert await _now(you, "Fix the bike") == {"name": NAME, "address": f"{STREET}, 1000 Exampleton"}

    there, back = sorted(await you.rows(), key=lambda row: row.at)
    assert (there.destination, back.origin) == (WORDS, WORDS)
    assert there.starts_at is not None
    stored = _stored(migrated_database)
    # The search reads what it should
    assert WORDS in stored["places"]
    assert {"changes", "travel_blocks", "blocks", "idempotency_keys"} <= {name for name, kept in stored.items() if kept}
    assert {name: found for name, kept in stored.items() if (found := [*filter(_of_google, kept)])} == {}

    # What Jess writes in the calendars, and what the device keeps to show offline
    day = await _read(you, f"/days/{there.starts_at.date()}", zone="UTC")
    assert WORDS in {trip["destination"] for trip in day["trips"]}
    calendars = you.google.events
    told = [calendars.kept(ME), calendars.kept(you.planning.desk.jess), day, await _read(you, "/decisions")]
    assert not [value for value in _values(told) if _of_google(value)]
    logged = repr(events) + caplog.text
    assert not [word for word in (NAME, STREET, str(LATITUDE), MAPS_KEY) if word in logged]


async def test_the_name_and_address_are_those_of_now_asked_again_after_ten_minutes(you: Traveller) -> None:
    await you.planning.task("Fix the bike")
    await _pick(you, "Fix the bike")
    first = {"name": NAME, "address": f"{STREET}, 1000 Exampleton"}
    you.maps.places = [each for each in you.maps.places if each["id"] != "shop"]
    you.put("shop", "Zephyr Moved", "Rue Neuve 1", LATITUDE)

    you.maps.requests.clear()
    assert await _now(you, "Fix the bike") == first
    assert you.maps.requests == []
    you.planning.now += KEPT
    assert await _now(you, "Fix the bike") == {"name": "Zephyr Moved", "address": "Rue Neuve 1, 1000 Exampleton"}


@pytest.mark.parametrize("why", ["no_key", "key_refused", "no_answer", "place_not_found"])
async def test_when_google_cannot_say_your_words_stay_and_the_trip_says_why(you: Traveller, why: str) -> None:
    await you.planning.task("Fix the bike")
    match why:
        case "no_key":
            [key] = [each for each in await _read(you, "/secrets") if each["connection"] == "google-maps"]
            gone = await you.planning.api.api.delete(f"/api/secrets/{key['id']}", headers=write_headers())
            assert gone.status_code < 300, gone.text
        case "key_refused":
            you.maps.refusals = {"places.googleapis.com": "BILLING_DISABLED"}
        case "no_answer":
            you.maps.unreachable = True
        case _:
            you.maps.places = [each for each in you.maps.places if each["id"] != "shop"]
            # What a search by your words would find
            you.put("another", WORDS, "Elsewhere 1", 50.9)
    await _pick(you, "Fix the bike")

    assert await _now(you, "Fix the bike") is None
    await you.planning.replan()
    await you.follow()
    assert {row.why for row in await you.rows()} == {why}
    assert you.travel() == []


async def test_a_replan_asks_once_for_each_place_by_its_id(you: Traveller) -> None:
    # Two shops found by the same words are two places
    you.put("shop-2", "Other Example", "Avenue du Parc 3", 50.8934)
    for title, ref in (("Fix the bike", "shop"), ("Buy a lamp", "shop"), ("Fix the lamp", "shop-2")):
        await you.planning.task(title)
        await _pick(you, title, ref)
    you.maps.requests.clear()

    await you.planning.replan()
    await you.follow()

    asked = [each for each in you.maps.requests if each.url.path.startswith("/v1/places")]
    located = [each.url.path.rpartition("/")[2] for each in asked if each.method == "GET"]
    assert sorted(each for each in located if each.startswith("shop")) == ["shop", "shop-2"]
    assert WORDS not in {json.loads(each.content)["input"] for each in asked if each.method == "POST"}
    ends = [{row.origin_place_id, row.destination_place_id} for row in await you.rows() if row.starts_at]
    assert [each for each in ends if len(each) == 2 and None not in each]
