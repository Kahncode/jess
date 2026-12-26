"""
The Google Maps key (tech §1.5, §5.1): tested before it is saved, and sent to the Maps hosts alone.

Jess's API with the real `secrets` service and a fake Google beyond it.
"""

import base64
import json
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from httpx2 import Response
from structlog.testing import capture_logs

from jess.commands.connections.broker import BrokerLink
from jess.commands.places.memory import PlaceMemory
from jess.commands.travel.memory import RouteMemory
from jess.commands.travel.rules import TravelMode
from jess.commands.travel.times import Travel, Trip, travel_time
from jess.db.database import Database
from jess.providers.places import Position
from jess.providers.routes import Moment
from jess.settings import JessSettings
from shared.forward_contract import ForwardRequest
from shared.maps_contract import KEY_HEADER, MAPS_CONNECTION
from shared.secrets_contract import Kind
from tests.connected_jess import ConnectedJess, connected_jess
from tests.fake_google.maps_api import HOME, MAPS_KEY, MAPS_PROJECT, PLACES_HOST, ROUTES_HOST
from tests.secrets_service import details
from tests.test_off_site import _kept_requests
from tests.test_places import _contacts, _found, _give_key, _item, _live_at, _set, _with_contacts

_TRIP = Trip(Position(50.85, 4.35), Position(50.86, 4.36), Moment(datetime.now(UTC)))
_END = {"location": {"latLng": {"latitude": 50.85, "longitude": 4.35}}}
_ROUTE = {"origin": _END, "destination": _END, "travelMode": "BICYCLE"}


def _route(path: str = "directions/v2:computeRoutes?fields=routes.duration", **changed: Any) -> dict[str, Any]:  # noqa: ANN401
    """The one request to Routes that goes out, as a change of the request below, itself changed."""
    body = base64.b64encode(json.dumps(_ROUTE | changed).encode())
    return {"url": f"https://{ROUTES_HOST}/{path}", "method": "POST", "body": body}


_REFUSED_ROUTES = [
    _route("distanceMatrix/v2:computeRouteMatrix?fields=duration"),
    _route("directions/v2:computeRoutes"),
    _route("directions/v2:computeRoutes?fields=*"),
    _route("directions/v2:computeRoutes?fields=routes.duration,routes.polyline"),
    _route("directions/v2:computeRoutes?fields=routes.duration&fields=routes.legs"),
    _route("directions/v2:computeRoutes?fields=routes.duration&key=another"),
    _route() | {"method": "GET", "body": b""},
    _route() | {"body": b""},
    _route() | {"body": base64.b64encode(b"not json")},
    _route() | {"headers": {"X-Goog-FieldMask": "*"}},
    _route(travelMode="TWO_WHEELER"),
    _route(origin={"address": "12 Example Street, Exampleton"}),
    _route(origin=_END | {"placeId": "garage-1"}),
    _route(intermediates=[_END]),
    _route(computeAlternativeRoutes=True),
    _route(routingPreference="TRAFFIC_AWARE_OPTIMAL"),
]


@pytest.fixture
async def jess(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path
) -> AsyncIterator[ConnectedJess]:
    async with connected_jess(settings, database, user_id, tmp_path) as jess:
        yield jess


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
        async with database.transaction(user_id=user_id) as session:
            travel = Travel(session, jess.secrets, RouteMemory(), PlaceMemory(), datetime.now(UTC))
            times = [await travel_time(travel, _TRIP, TravelMode.BIKE)]
            maps.refusals = {ROUTES_HOST: "BILLING_DISABLED"}
            times.append(await travel_time(travel, _TRIP, TravelMode.TAXI))
        (secret,) = [
            each for each in (await jess.api.get("/api/secrets")).json() if each["connection"] == MAPS_CONNECTION
        ]

    assert secret["allowed_hosts"] == [PLACES_HOST, ROUTES_HOST]
    holding = [each for each in jess.google.requests if MAPS_KEY in repr(each.headers.raw) + str(each.url)]
    assert holding
    assert {each.url.host for each in holding} == {PLACES_HOST, ROUTES_HOST}
    assert not [each for each in holding if MAPS_KEY in str(each.url) or MAPS_KEY.encode() in each.content]
    seen = repr(times) + repr(events) + caplog.text + "".join(each.text + repr(each.headers) for each in answers)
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
        *_REFUSED_ROUTES,
        {"method": "DELETE"},
        {"headers": {"X-Goog-User-Project": "another"}},
        {"secret_header": "Authorization", "secret_prefix": "Bearer "},
        {"connection": "openrouter"},
    ):
        with pytest.raises(Exception, match=r"vault"):
            await jess.secrets.forward(ForwardRequest.model_validate(base | change))
    assert jess.google.requests == []
    await jess.secrets.forward(ForwardRequest.model_validate(base | _route()))
    assert [json.loads(each.content) for each in jess.google.requests] == [_ROUTE]
    jess.google.requests.clear()
    link = BrokerLink(jess.secrets, user_id, MAPS_CONNECTION, secret_id, KEY_HEADER)
    await link.get(f"https://{PLACES_HOST}/v1/places/garage-1", {"fields": "location"})
    assert len(jess.google.requests) == 1


async def test_no_other_field_takes_a_maps_key(jess: ConnectedJess) -> None:
    """Its hosts are fixed: a page can't have it saved for others."""
    asked = details(MAPS_CONNECTION, Kind.MAPS_KEY, allowed_hosts=["evil.example"])
    refused = await jess.write("/api/secrets/fields", asked.model_dump(mode="json"))
    assert (refused.status_code, refused.json()["error"]) == (422, "invalid_value")
