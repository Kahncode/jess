"""
Where an item happens (features §3, tech §5.1), with and without a Google Maps key.

Jess's API with the real `secrets` service and a fake Google beyond it. The key goes to the Maps hosts alone, and of
your contacts only what you pick is kept.
"""

import json
import logging
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from httpx2 import Response
from sqlalchemy import text
from structlog.testing import capture_logs

from jess.db.database import Database
from jess.settings import JessSettings
from tests.conftest import write_headers
from tests.connected_jess import VALUE_HEADERS, ConnectedJess, connected_jess
from tests.fake_google.maps_api import HOME, MAPS_KEY, PLACES_HOST
from tests.test_off_site import _kept_requests

MARTA = {
    "names": [{"displayName": "Marta Example"}],
    "emailAddresses": [{"value": "marta@example.com"}],
    "addresses": [{"formattedValue": "Rue Basse 4\n1000 Exampleton"}],
}
MARC = {
    "names": [{"displayName": "Marc Sample"}],
    "addresses": [{"formattedValue": "Quai 7, Exampleton"}, {"formattedValue": "Place 9, Exampleton"}],
}


@pytest.fixture
async def jess(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path
) -> AsyncIterator[ConnectedJess]:
    async with connected_jess(settings, database, user_id, tmp_path) as jess:
        yield jess


async def _item(jess: ConnectedJess, title: str = "Pick up the car") -> str:
    made = await jess.write("/api/items", {"title": title, "space_id": str(jess.space)})
    return made.json()["value"]["id"]


async def _set(jess: ConnectedJess, item: str, **place: str) -> dict[str, Any]:
    done = await jess.api.put(f"/api/items/{item}/place", headers=write_headers(), json=place)
    assert done.status_code == 200, done.text
    return done.json()


async def _change(jess: ConnectedJess, item: str, place_id: str | None) -> Response:
    return await jess.api.patch(f"/api/items/{item}", headers=write_headers(), json={"place_id": place_id})


async def _place(jess: ConnectedJess, item: str) -> dict[str, Any] | None:
    return (await jess.api.get(f"/api/items/{item}")).json()["place"]


async def _undo(jess: ConnectedJess, done: dict[str, Any]) -> Response:
    return await jess.write(f"/api/activity/{done['change_set_id']}/undo")


async def _give_key(jess: ConnectedJess, key: str = MAPS_KEY) -> Response:
    opened = await jess.write("/api/places/maps-key/fields")
    return await jess.api.post(opened.json()["path"], headers=VALUE_HEADERS, content=key.encode())


async def _found(jess: ConnectedJess, typed: str, lookup: UUID | None = None) -> dict[str, Any]:
    asked = {"q": typed, "lookup": str(lookup or uuid.uuid4())}
    return (await jess.api.get("/api/places/found", params=asked)).json()


async def _contacts(jess: ConnectedJess, typed: str) -> dict[str, Any]:
    return (await jess.api.get("/api/places/contacts", params={"q": typed})).json()


async def _live_at(jess: ConnectedJess, address: str) -> None:
    await jess.api.patch("/api/settings", headers=write_headers(), json={"home_place": address})


async def _with_contacts(jess: ConnectedJess) -> None:
    await jess.sign_in(await jess.add(), "1001")
    jess.google.accounts["1001"].put_contact("c1", MARTA)
    jess.google.accounts["1001"].put_contact("c2", MARC)


async def _rows(database: Database, user_id: UUID, query: str) -> list[dict[str, Any]]:
    async with database.transaction(user_id=user_id) as session:
        return [dict(row) for row in (await session.execute(text(query))).mappings()]


async def test_without_a_key_an_address_is_kept_as_typed_changed_removed_and_undone(jess: ConnectedJess) -> None:
    item = await _item(jess)
    assert await _found(jess, "Garage") == {"state": "no_key", "found": []}

    set_first = await _set(jess, item, source="typed", address="  Rue Haute 12 ")
    first = await _place(jess, item)
    assert first is not None
    assert (first["address"], first["name"], first["untrusted"]) == ("Rue Haute 12", None, False)

    changed = await _set(jess, item, source="typed", address="Avenue du Parc 3")
    assert (await _undo(jess, changed)).status_code == 200
    assert await _place(jess, item) == first

    removed = await _change(jess, item, None)
    assert await _place(jess, item) is None
    assert (await _undo(jess, removed.json())).status_code == 200
    assert await _place(jess, item) == first
    assert (await _change(jess, item, str(uuid.uuid4()))).status_code == 409

    # One place for both, so it stays while the second item is there
    second = await _item(jess, "Pay the garage")
    again = await _set(jess, second, source="typed", address="rue haute 12")
    assert again["value"]["place_id"] == first["id"]
    assert (await _undo(jess, set_first)).status_code == 409
    assert (await _undo(jess, again)).status_code == 200
    assert (await _undo(jess, set_first)).status_code == 200
    assert (await jess.api.get("/api/places")).json()["used"] == []


async def test_home_follows_your_settings(jess: ConnectedJess) -> None:
    item = await _item(jess)
    refused = await jess.api.put(f"/api/items/{item}/place", headers=write_headers(), json={"source": "home"})
    assert (refused.status_code, refused.json()["error"]) == (409, "no_home")

    # Pasted with a tab, which no place's address holds
    await _live_at(jess, HOME.replace(", ", ",\t"))
    await _set(jess, item, source="home")
    kept = await _place(jess, item)
    assert kept is not None
    assert kept["address"] == HOME
    await _live_at(jess, "3 New Street, Exampleton")

    place = await _place(jess, item)
    assert place is not None
    assert (place["source"], place["address"]) == ("home", "3 New Street, Exampleton")
    # Listed as home, never among the others
    assert (await jess.api.get("/api/places")).json() == {"home": "3 New Street, Exampleton", "used": []}


async def test_with_a_key_places_are_suggested_and_picked_in_one_session(
    jess: ConnectedJess, database: Database, user_id: UUID
) -> None:
    assert (await _give_key(jess)).json()["name"] == "Google Maps key"
    await _live_at(jess, HOME)
    item, lookup, maps = await _item(jess), uuid.uuid4(), jess.google.maps

    first, _ = (await _found(jess, "garage ex", lookup))["found"]
    assert first == {
        "ref": "garage-1",
        "name": "Garage Example",
        "address": "Rue Haute 12",
        "kind": "Car repair",
        "meters_from_home": 1400,
    }
    maps.sessions.clear()
    await _found(jess, "garage example", lookup)
    chosen = {name: first[name] for name in ("ref", "name", "address")}
    done = await _set(jess, item, source="google", lookup=str(lookup), **chosen)
    # Home was located once, in a session of its own
    assert maps.sessions == [str(lookup)] * 2
    assert maps.requests[-1].url.params["fields"] == "formattedAddress,location"

    place = await _place(jess, item)
    assert place is not None
    assert (place["address"], place["untrusted"]) == ("Rue Haute 12, 1000 Exampleton", True)
    (row,) = await _rows(database, user_id, "SELECT latitude, longitude, source_ref FROM places")
    assert row == {"latitude": 50.85, "longitude": 4.35, "source_ref": "garage-1"}
    assert (await _undo(jess, done)).status_code == 200
    assert (await _place(jess, item), await _rows(database, user_id, "SELECT id FROM places")) == (None, [])


async def test_a_lookup_that_fails_says_so_and_stops_no_choice(jess: ConnectedJess) -> None:
    await _give_key(jess)
    item, maps = await _item(jess), jess.google.maps

    maps.refusals = {PLACES_HOST: "BILLING_DISABLED"}
    assert (await _found(jess, "garage"))["state"] == "key_refused"
    maps.unreachable = True
    assert (await _found(jess, "garage"))["state"] == "no_answer"

    # Suggested just before: what the suggestion said is kept
    await _set(
        jess, item, source="google", ref="garage-1", name="Garage", address="Rue Haute 12", lookup=str(uuid.uuid4())
    )
    place = await _place(jess, item)
    assert place is not None
    assert (place["name"], place["address"]) == ("Garage", "Rue Haute 12")


async def test_of_your_contacts_only_the_one_you_pick_is_kept(
    jess: ConnectedJess, database: Database, user_id: UUID, caplog: pytest.LogCaptureFixture
) -> None:
    await _with_contacts(jess)
    item = await _item(jess)
    caplog.set_level(logging.DEBUG)
    with capture_logs() as events:
        assert await _contacts(jess, "") == {"found": [], "unread": False}
        found = (await _contacts(jess, "mar"))["found"]
    marta = {"ref": "people/c1", "name": "Marta Example", "address": "Rue Basse 4, 1000 Exampleton"}
    assert [each["address"] for each in found] == [marta["address"], "Quai 7, Exampleton", "Place 9, Exampleton"]
    assert found[0] == marta
    seen = repr(events) + caplog.text
    assert "/api/places/contacts" in seen
    assert not [word for word in ("Marta", "Basse", "Marc", "'mar'", "example.com") if word in seen]

    await _set(jess, item, source="contact", **marta)

    kept = await _rows(database, user_id, "SELECT name, address, untrusted FROM places")
    assert kept == [{"name": marta["name"], "address": marta["address"], "untrusted": True}]
    history = json.dumps(await _rows(database, user_id, "SELECT before::text, after::text FROM changes"), default=str)
    assert "Marta" in history
    assert not [word for word in ("Marc", "Quai 7", "marta@") if word in history + await _kept_requests(database)]


async def test_a_search_typed_once_signed_out_is_not_logged(jess: ConnectedJess) -> None:
    jess.api.cookies.clear()
    with capture_logs() as events:
        refused = await jess.api.get("/api/places/contacts", params={"q": "marta"})
    assert refused.status_code == 401
    assert "/api/places/contacts" in repr(events)
    assert "marta" not in repr(events)


async def test_contacts_that_cant_be_read_are_said(jess: ConnectedJess) -> None:
    await _with_contacts(jess)
    jess.google.switched_off.add("people")

    assert await _contacts(jess, "mar") == {"found": [], "unread": True}
