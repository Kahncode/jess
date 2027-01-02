"""
The Google Maps key (tech §5.1): the only requests it goes out with, and its test before it is saved.

It isn't an account's: it goes as it is, in one header, on two requests to the Places API and one to the Routes API
(`jess_secrets.google.route_request`).
"""

import asyncio
import re
from collections.abc import Mapping
from http import HTTPStatus
from typing import Any
from uuid import UUID

import httpx2
from pydantic import BaseModel, ValidationError
from starlette.concurrency import run_in_threadpool

from jess_secrets.errors import InvalidValueError, RefusedAddressError, RefusedHeaderError, VaultError
from jess_secrets.google.allowlist import Address
from jess_secrets.google.route_request import checked_body, is_route
from jess_secrets.vault import Vault
from shared.forward_contract import ForwardRequest
from shared.maps_contract import KEY_HEADER, MAPS_CONNECTION, PLACES_HOST, ROUTES_HOST, MapsKeyTest, MapsProblem
from shared.secrets_contract import Kind, SecretDetails

_TIMEOUT_SECONDS = 15
_KEY = re.compile(r"[\x21-\x7e]{1,500}")
_PLACE_ID = re.compile(r"[A-Za-z0-9_-]{1,1024}")
_SUGGESTIONS = Address(PLACES_HOST, ("v1", "places:autocomplete"), frozenset({"fields"}))
_REQUESTS = {
    "POST": _SUGGESTIONS,
    "GET": Address(PLACES_HOST, ("v1", "places", _PLACE_ID), frozenset({"fields", "languageCode", "sessionToken"})),
}
_JSON = {"Content-Type": "application/json"}

_POINTS = ((50.8467, 4.3525), (50.8949, 4.3415))  # two landmarks of Brussels
_TESTS: dict[str, tuple[str, dict[str, Any]]] = {
    PLACES_HOST: (
        "/v1/places:autocomplete?fields=suggestions.placePrediction.placeId",
        {"input": "Brussels"},
    ),
    ROUTES_HOST: (
        "/directions/v2:computeRoutes?fields=routes.duration",
        {
            name: {"location": {"latLng": {"latitude": latitude, "longitude": longitude}}}
            for name, (latitude, longitude) in zip(("origin", "destination"), _POINTS, strict=True)
        },
    ),
}
_SWITCHED_OFF = {PLACES_HOST: MapsProblem.PLACES_OFF, ROUTES_HOST: MapsProblem.ROUTES_OFF}
_REASONS = {
    "API_KEY_INVALID": MapsProblem.WRONG_KEY,
    "BILLING_DISABLED": MapsProblem.NO_BILLING,
    "API_KEY_SERVICE_BLOCKED": MapsProblem.KEY_LIMITED,
    "API_KEY_IP_ADDRESS_BLOCKED": MapsProblem.KEY_LIMITED,
    "API_KEY_HTTP_REFERRER_BLOCKED": MapsProblem.KEY_LIMITED,
    "API_KEY_ANDROID_APP_BLOCKED": MapsProblem.KEY_LIMITED,
    "API_KEY_IOS_APP_BLOCKED": MapsProblem.KEY_LIMITED,
}


class MapsKeyRefusedError(VaultError):
    """The key failed its test: nothing was saved."""

    def __init__(self, test: MapsKeyTest) -> None:
        super().__init__("the Maps key failed its test")
        self.test = test


def is_maps(connection: str) -> bool:
    return connection == MAPS_CONNECTION


def checked(request: ForwardRequest, url: httpx2.URL) -> ForwardRequest:
    """The request as it may go out with the key: one of the list, with no header of its own."""
    body = request.body
    if is_route(request.method, url):
        body = checked_body(url, body)
    elif not _is_place(request, url):
        raise RefusedAddressError
    if (request.secret_header.lower(), request.secret_prefix) != (KEY_HEADER.lower(), "") or request.headers:
        raise RefusedHeaderError
    return request.model_copy(update={"headers": _JSON if body else {}, "body": body})


def _is_place(request: ForwardRequest, url: httpx2.URL) -> bool:
    address = _REQUESTS.get(request.method)
    return address is not None and address.allows(url) and bool(request.body) == (request.method == "POST")


async def save_key(
    vault: Vault, client: httpx2.AsyncClient, user: UUID, value: str, lost_id: UUID | None = None
) -> UUID:
    """
    Test the key typed into a secure field, then save it in place of the one there was. Its secret's id.

    `lost_id`: the one it had in a vault that was lost, used again when this vault holds none.
    """
    key = value.strip()
    if not _KEY.fullmatch(key):
        raise InvalidValueError
    test = await _test(client, key)
    if not test.passed:
        raise MapsKeyRefusedError(test)
    return await run_in_threadpool(_save, vault, user, key, lost_id)


def _save(vault: Vault, user: UUID, key: str, lost_id: UUID | None) -> UUID:
    ids = vault.ids(user, Kind.MAPS_KEY)
    if not ids:
        return vault.store(user=user, details=_DETAILS, value=key, secret_id=lost_id)
    vault.replace(ids[-1], key, user=user)
    return ids[-1]


_DETAILS = SecretDetails(
    name="Google Maps key",
    purpose="For places and travel time",
    kind=Kind.MAPS_KEY,
    connection=MAPS_CONNECTION,
    standalone=True,
    allowed_hosts=[PLACES_HOST, ROUTES_HOST],
    get_again="Google Cloud, APIs and services, Credentials, Create API key",
)


async def _test(client: httpx2.AsyncClient, key: str) -> MapsKeyTest:
    (places, first), (routes, second) = await asyncio.gather(
        _ask(client, PLACES_HOST, key), _ask(client, ROUTES_HOST, key)
    )
    return MapsKeyTest(places=places, routes=routes, project=first or second)


async def _ask(client: httpx2.AsyncClient, host: str, key: str) -> tuple[MapsProblem | None, str | None]:
    """What is wrong, None once it answered, and the key's project if the refusal named it."""
    path, body = _TESTS[host]
    try:
        async with asyncio.timeout(_TIMEOUT_SECONDS):
            answer = await client.post(f"https://{host}{path}", json=body, headers={KEY_HEADER: key})
    except httpx2.HTTPError, TimeoutError:
        return MapsProblem.NO_ANSWER, None
    # Without a body when it has none of the fields asked for: the key works
    if answer.status_code in {HTTPStatus.OK, HTTPStatus.NO_CONTENT}:
        return None, None
    refusal = _refusal(answer.content)
    problems = _REASONS | {"SERVICE_DISABLED": _SWITCHED_OFF[host]}
    problem = next((problems[each.reason] for each in refusal if each.reason in problems), MapsProblem.NO_ANSWER)
    projects = (each.metadata.get("consumer", "").removeprefix("projects/") for each in refusal)
    return problem, next((each for each in projects if re.fullmatch(r"[0-9]{1,30}", each)), None)


class _Detail(BaseModel):
    reason: str = ""
    metadata: Mapping[str, str] = {}


class _Error(BaseModel):
    details: list[_Detail] = []


class _Refused(BaseModel):
    error: _Error


def _refusal(body: bytes) -> list[_Detail]:
    try:
        return _Refused.model_validate_json(body).error.details
    except ValidationError:
        return []
