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

from jess.commands.connections.broker import BrokerLink
from jess.db.database import Database
from jess.settings import JessSettings
from shared.maps_contract import KEY_HEADER, MAPS_CONNECTION
from shared.secrets_contract import ForwardRequest, Kind
from tests.conftest import write_headers
from tests.connected_jess import VALUE_HEADERS, ConnectedJess, connected_jess
from tests.fake_google.maps_api import HOME, MAPS_KEY, MAPS_PROJECT, PLACES_HOST, ROUTES_HOST
from tests.secrets_service import details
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

    await _live_at(jess, HOME)
    await _set(jess, item, source="home")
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


async def test_contacts_that_cant_be_read_are_said(jess: ConnectedJess) -> None:
    await _with_contacts(jess)
    jess.google.switched_off.add("people")

    assert await _contacts(jess, "mar") == {"found": [], "unread": True}


@pytest.mark.parametrize(
    ("refusals", "key", "places", "routes"),
    [
        ({}, "another-key", "wrong_key", "wrong_key"),
        ({PLACES_HOST: "SERVICE_DISABLED"}, MAPS_KEY, "places_off", None),
        ({ROUTES_HOST: "SERVICE_DISABLED"}, MAPS_KEY, None, "routes_off"),
        ({ROUTES_HOST: "API_KEY_SERVICE_BLOCKED"}, MAPS_KEY, None, "key_limited"),
        ({PLACES_HOST: "BILLING_DISABLED", ROUTES_HOST: "BILLING_DISABLED"}, MAPS_KEY, "no_billing", "no_billing"),
        ({PLACES_HOST: "SOMETHING_NEW"}, MAPS_KEY, "no_answer", None),
    ],
)
async def test_a_key_that_lacks_something_is_refused_saying_what_and_not_saved(
    jess: ConnectedJess, refusals: dict[str, str], key: str, places: str | None, routes: str | None
) -> None:
    jess.google.maps.refusals = refusals

    refused = await _give_key(jess, key)

    project = MAPS_PROJECT if refusals else None
    assert (refused.status_code, refused.json()["error"]) == (422, "maps_key_refused")
    assert refused.json()["test"] == {"places": places, "routes": routes, "project": project}
    assert (await jess.api.get("/api/secrets")).json() == []


async def test_the_key_reaches_only_the_maps_hosts_and_never_the_browser_or_a_log(
    jess: ConnectedJess, database: Database, user_id: UUID, caplog: pytest.LogCaptureFixture
) -> None:
    await _with_contacts(jess)
    await _live_at(jess, HOME)
    item, maps = await _item(jess), jess.google.maps
    caplog.set_level(logging.DEBUG)
    answers: list[Response] = []

    async def _keep(answer: Response) -> None:
        await answer.aread()
        answers.append(answer)

    jess.api.event_hooks["response"].append(_keep)
    with capture_logs() as events:
        maps.refusals = {ROUTES_HOST: "SERVICE_DISABLED"}  # Google's words then hold the key
        await _give_key(jess)
        maps.refusals = {}
        await _give_key(jess)
        await _give_key(jess)  # replaced by itself
        await _found(jess, "garage")
        await _contacts(jess, "mar")
        await _set(jess, item, source="home")
        maps.refusals = {PLACES_HOST: "BILLING_DISABLED"}
        await _found(jess, "garage")
        (secret,) = [
            each for each in (await jess.api.get("/api/secrets")).json() if each["connection"] == MAPS_CONNECTION
        ]

    assert secret["allowed_hosts"] == [PLACES_HOST, ROUTES_HOST]
    holding = [each for each in jess.google.requests if MAPS_KEY in repr(each.headers.raw) + str(each.url)]
    assert holding
    assert {each.url.host for each in holding} == {PLACES_HOST, ROUTES_HOST}
    assert not [each for each in holding if MAPS_KEY in str(each.url) or MAPS_KEY.encode() in each.content]
    seen = repr(events) + caplog.text + "".join(each.text + repr(each.headers) for each in answers)
    assert MAPS_KEY not in seen + await _kept_requests(database)
    await _refuses_everything_else(jess, user_id, UUID(secret["id"]))


async def _refuses_everything_else(jess: ConnectedJess, user_id: UUID, secret_id: UUID) -> None:
    """The broker, asked with the key for what isn't on its list: nothing leaves."""
    jess.google.requests.clear()
    base = {"user": user_id, "connection": MAPS_CONNECTION, "secret_id": secret_id, "secret_prefix": ""}
    base |= {"method": "GET", "url": f"https://{PLACES_HOST}/v1/places/garage-1?fields=location"}
    base |= {"secret_header": KEY_HEADER}
    for change in (
        {"url": "https://people.googleapis.com/v1/places/garage-1"},
        {"url": f"https://{PLACES_HOST}.evil.example/v1/places/garage-1"},
        {"url": f"https://{PLACES_HOST}/v1/places/garage-1/photos/1/media"},
        {"url": f"https://{PLACES_HOST}/v1/places/garage-1?key=another"},
        {"url": f"https://{PLACES_HOST}/v1/places:searchText", "method": "POST"},
        {"url": f"https://{ROUTES_HOST}/directions/v2:computeRoutes", "method": "POST"},
        {"method": "DELETE"},
        {"headers": {"X-Goog-User-Project": "another"}},
        {"secret_header": "Authorization", "secret_prefix": "Bearer "},
        {"connection": "openrouter"},
    ):
        with pytest.raises(Exception, match=r"vault"):
            await jess.secrets.forward(ForwardRequest.model_validate(base | change))
    assert jess.google.requests == []
    link = BrokerLink(jess.secrets, user_id, MAPS_CONNECTION, secret_id, KEY_HEADER)
    await link.get(f"https://{PLACES_HOST}/v1/places/garage-1", {"fields": "location"})
    assert len(jess.google.requests) == 1


async def test_no_other_field_takes_a_maps_key(jess: ConnectedJess) -> None:
    """Its hosts are fixed: a page can't have it saved for others."""
    asked = details(MAPS_CONNECTION, Kind.MAPS_KEY, allowed_hosts=["evil.example"])
    refused = await jess.write("/api/secrets/fields", asked.model_dump(mode="json"))
    assert (refused.status_code, refused.json()["error"]) == (422, "invalid_value")
