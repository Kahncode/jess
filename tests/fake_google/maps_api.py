"""Google Maps' Places and Routes APIs of the fake Google: a key, what its project lacks, and a few invented places."""

import json
from dataclasses import dataclass, field
from typing import Any

import httpx2

from tests.fake_google.routes_api import FakeRoutes

PLACES_HOST, ROUTES_HOST = "places.googleapis.com", "routes.googleapis.com"
MAPS_KEY = "invented-maps-key-7be2"
MAPS_PROJECT = "987654321098"
HOME = "12 Example Street, Exampleton"
_NEAR_HOME = {"latitude": 50.85, "longitude": 4.35}


def _place(place_id: str, name: str, street: str, kinds: list[str]) -> dict[str, Any]:
    return {"id": place_id, "name": name, "street": street, "kinds": kinds, "location": _NEAR_HOME}


@dataclass
class FakeMaps:
    # Why Google refuses, by host, as the reason it gives: `SERVICE_DISABLED`, `BILLING_DISABLED`…
    refusals: dict[str, str] = field(default_factory=dict)
    unreachable: bool = False
    # The session of each request that names one, in order
    sessions: list[str] = field(default_factory=list)
    requests: list[httpx2.Request] = field(default_factory=list)
    routes: FakeRoutes = field(default_factory=FakeRoutes)
    places: list[dict[str, Any]] = field(
        default_factory=lambda: [
            _place("garage-1", "Garage Example", "Rue Haute 12", ["car_repair", "point_of_interest", "establishment"]),
            _place("garage-2", "Garage Example", "Avenue du Parc 3", ["car_repair", "establishment"]),
            _place("home-1", "12 Example Street", "Exampleton", ["street_address", "geocode"]),
        ]
    )

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self.unreachable:
            msg = "no answer"
            raise httpx2.ConnectError(msg, request=request)
        if request.headers.get("x-goog-api-key") != MAPS_KEY:
            return _refused(400, "INVALID_ARGUMENT", "API_KEY_INVALID", None)
        if reason := self.refusals.get(request.url.host):
            return _refused(403, "PERMISSION_DENIED", reason, MAPS_PROJECT)
        fields = request.url.params.get("fields", "")
        if not fields or "*" in fields:
            return _refused(400, "INVALID_ARGUMENT", "FIELD_MASK_REQUIRED", None)
        if request.method == "POST":
            body = json.loads(request.content)
            if request.url.host == PLACES_HOST:
                return self._suggest(body)
            answered = self.routes.answer(body, fields)
            return _refused(400, "INVALID_ARGUMENT", "", None) if answered is None else _json(answered)
        return self._details(request.url.path.rpartition("/")[2], fields, request.url.params)

    def _suggest(self, body: dict[str, Any]) -> httpx2.Response:
        self.sessions += [body["sessionToken"]] if "sessionToken" in body else []
        typed = body["input"].lower()
        found = [each for each in self.places if f"{each['name']}, {each['street']}".lower().startswith(typed)]
        return _json({"suggestions": [{"placePrediction": _prediction(each, body)} for each in found]} if found else {})

    def _details(self, place_id: str, fields: str, asked: httpx2.QueryParams) -> httpx2.Response:
        self.sessions += [asked["sessionToken"]] if "sessionToken" in asked else []
        place = next((each for each in self.places if each["id"] == place_id), None)
        if place is None:
            return _refused(404, "NOT_FOUND", "", None)
        # On two lines, with a control character: outside words are never trusted to be clean
        whole = place | {
            "displayName": {"text": place["name"]},
            "formattedAddress": f"{place['street']}\n1000 Exampleton\x07",
        }
        return _json({name: whole[name] for name in fields.split(",")})


def _prediction(place: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    form = {"mainText": {"text": place["name"]}, "secondaryText": {"text": place["street"]}}
    far = {"distanceMeters": 1400} if "origin" in body else {}
    return {"placeId": place["id"], "structuredFormat": form, "types": place["kinds"], **far}


def _json(body: dict[str, Any]) -> httpx2.Response:
    return httpx2.Response(200, json=body)


def _refused(code: int, status: str, reason: str, project: str | None) -> httpx2.Response:
    info: dict[str, Any] = {"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": reason}
    info |= {"domain": "googleapis.com", "metadata": {"consumer": f"projects/{project}"} if project else {}}
    error = {"code": code, "message": f"Google's words about {MAPS_KEY}", "status": status, "details": [info]}
    return httpx2.Response(code, json={"error": error})
