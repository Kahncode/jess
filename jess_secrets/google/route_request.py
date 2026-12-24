"""
The one request to the Routes API the Maps key goes out with (tech §3.7, §5.1): how long one trip takes.

`computeRoutes`, from one position to another, asking for times alone. What it says is read and written again here, so
nothing but the fields below leaves: no address, no stop on the way, no other part of a route.
"""

from typing import Annotated, Literal
from urllib.parse import parse_qsl

import httpx2
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError
from pydantic.alias_generators import to_camel

from jess_secrets.errors import RefusedAddressError
from jess_secrets.google.allowlist import Address
from shared.maps_contract import ROUTES_HOST

_ROUTE = Address(ROUTES_HOST, ("directions", "v2:computeRoutes"), frozenset({"fields"}))
_STEPS = "routes.legs.steps"
_FIELDS = frozenset(
    {
        "routes.duration",
        f"{_STEPS}.staticDuration",
        f"{_STEPS}.transitDetails.stopDetails.departureTime",
        f"{_STEPS}.transitDetails.stopDetails.arrivalTime",
    }
)


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, alias_generator=to_camel)


class _LatLng(_Part):
    latitude: Annotated[float, Field(ge=-90, le=90)]
    longitude: Annotated[float, Field(ge=-180, le=180)]


class _Location(_Part):
    lat_lng: _LatLng


class _Waypoint(_Part):
    location: _Location


class _Trip(_Part):
    origin: _Waypoint
    destination: _Waypoint
    travel_mode: Literal["BICYCLE", "DRIVE", "TRANSIT", "WALK"]
    routing_preference: Literal["TRAFFIC_AWARE"] | None = None
    departure_time: AwareDatetime | None = None
    arrival_time: AwareDatetime | None = None


def is_route(method: str, url: httpx2.URL) -> bool:
    return method == "POST" and _ROUTE.allows(url)


def checked_body(url: httpx2.URL, body: bytes) -> bytes:
    """The body as it may go out. Raises `RefusedAddressError` for anything not listed, in it or among the fields."""
    match parse_qsl(url.query.decode("ascii"), keep_blank_values=True):
        case [("fields", asked)] if set(asked.split(",")) <= _FIELDS:
            pass
        case _:
            raise RefusedAddressError
    try:
        trip = _Trip.model_validate_json(body)
    except ValidationError:
        raise RefusedAddressError from None
    return trip.model_dump_json(by_alias=True, exclude_none=True).encode()
