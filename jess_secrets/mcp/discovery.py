"""
What a server asks for before it lets Jess in, from its address alone (MCP's authorization, RFC 9728 and RFC 8414).

A server says who signs people in to it, and that one says where. Each address is checked like any other
(`jess_secrets.mcp.web`), what each says of itself must be about itself, and one that doesn't do PKCE is refused.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any

import httpx2

from jess_secrets.errors import NoAnswerError, RefusedAddressError
from jess_secrets.mcp.errors import McpRefusedError
from jess_secrets.mcp.web import ask, public_address
from shared.mcp_contract import McpLook, McpRefusal, Way

_ACCEPT = {"Accept": "application/json, text/event-stream"}
_HELLO = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "Jess", "version": "1"}},
}
_PARAMETER = re.compile(r'(\w+)="([^"]*)"')
_SCOPE = re.compile(r"[\x21\x23-\x5b\x5d-\x7e]{1,200}")
_MAX_SCOPES = 50


@dataclass(frozen=True)
class SignInPlace:
    """Where one signs in to a server."""

    issuer: str
    authorize: str
    token: str
    # None: Jess can't register itself there
    register: str | None
    scopes: tuple[str, ...]
    # What the token is for: it must not work at another server
    resource: str
    names_itself: bool
    methods: tuple[str, ...]


async def look(http: httpx2.AsyncClient, address: str) -> McpLook:
    """What the server asks for, and the ways to sign in it leaves."""
    asks = await _asks_for(http, address)
    if asks is None:
        return McpLook(ways=(Way.OPEN,))
    try:
        place = await _place(http, address, asks)
    except McpRefusedError:
        return McpLook(ways=(Way.KEY,))
    return McpLook(ways=ways_at(place))


def ways_at(place: SignInPlace) -> tuple[Way, ...]:
    return ((Way.REGISTRATION,) if place.register else ()) + (Way.KEY, Way.APP)


async def find_sign_in(http: httpx2.AsyncClient, address: str) -> SignInPlace:
    return await _place(http, address, await _asks_for(http, address) or "")


async def _asks_for(http: httpx2.AsyncClient, address: str) -> str | None:
    """The words it refuses a stranger with, its `WWW-Authenticate`; None: it lets anyone in."""
    answer, content = await ask(http, "POST", address, json=_HELLO, headers=_ACCEPT)
    streams = answer.headers.get("content-type", "").lower().startswith("text/event-stream")
    if answer.is_success and (streams or (content or {}).get("jsonrpc") == "2.0"):
        return None
    if answer.is_client_error and answer.status_code != HTTPStatus.UNAUTHORIZED:
        # The older transport, whose address only takes a GET
        answer, _ = await ask(http, "GET", address, headers={"Accept": "text/event-stream"})
        if answer.is_success and answer.headers.get("content-type", "").lower().startswith("text/event-stream"):
            return None
    if answer.status_code == HTTPStatus.UNAUTHORIZED:
        return answer.headers.get("www-authenticate", "")
    if answer.is_server_error:
        raise NoAnswerError
    raise McpRefusedError(McpRefusal.NOT_A_SERVER)


async def _place(http: httpx2.AsyncClient, address: str, asks: str) -> SignInPlace:
    said = dict(_PARAMETER.findall(asks))
    url, _ = public_address(address)
    about = await _about_server(http, url, said.get("resource_metadata"))
    issuers = about.get("authorization_servers")
    issuer = issuers[0] if isinstance(issuers, list) and issuers else _origin(url)
    if isinstance(issuer, str):
        for candidate in _metadata_addresses(issuer):
            found = await _json_at(http, candidate)
            # Another one's word about itself is no word about this one
            if found is not None and str(found.get("issuer")).rstrip("/") == issuer.rstrip("/"):
                scopes = said.get("scope", "").split() or about.get("scopes_supported")
                return _checked(found, scopes, str(about.get("resource") or address))
    raise McpRefusedError(McpRefusal.NO_SIGN_IN, ways=(Way.KEY,))


async def _about_server(http: httpx2.AsyncClient, url: httpx2.URL, given: str | None) -> dict[str, Any]:
    path = url.path.rstrip("/")
    known = f"{_origin(url)}/.well-known/oauth-protected-resource"
    for address in dict.fromkeys(each for each in (given, f"{known}{path}", known) if each):
        found = await _json_at(http, address)
        if found is not None and _covers(found.get("resource"), url):
            return found
    return {}


def _covers(resource: object, url: httpx2.URL) -> bool:
    """Whether what is described is this server, or all of its site."""
    try:
        described = httpx2.URL(str(resource))
    except httpx2.InvalidURL, ValueError:
        return False
    path = described.path.rstrip("/")
    return _origin(described) == _origin(url) and (url.path == path or url.path.startswith(f"{path}/"))


async def _json_at(http: httpx2.AsyncClient, address: str) -> dict[str, Any] | None:
    try:
        answer, content = await ask(http, "GET", address, headers={"Accept": "application/json"})
    except RefusedAddressError:
        return None
    return content if answer.is_success else None


def _metadata_addresses(issuer: str) -> Iterator[str]:
    try:
        url, _ = public_address(issuer)
    except RefusedAddressError:
        return
    origin, path = _origin(url), url.path.rstrip("/")
    yield f"{origin}/.well-known/oauth-authorization-server{path}"
    yield f"{origin}/.well-known/openid-configuration{path}"
    if path:
        yield f"{origin}{path}/.well-known/openid-configuration"


def _checked(found: dict[str, Any], scopes: object, resource: str) -> SignInPlace:
    register = found.get("registration_endpoint")
    challenges = found.get("code_challenge_methods_supported")
    methods = found.get("token_endpoint_auth_methods_supported")
    try:
        authorize, token = str(found["authorization_endpoint"]), str(found["token_endpoint"])
        for each in (authorize, token, *([register] if register else [])):
            public_address(str(each))
    except KeyError, RefusedAddressError:
        raise McpRefusedError(McpRefusal.NO_SIGN_IN, ways=(Way.KEY,)) from None
    if not isinstance(challenges, list) or "S256" not in challenges:
        raise McpRefusedError(McpRefusal.NO_SIGN_IN, ways=(Way.KEY,))
    asked = [each for each in scopes if isinstance(each, str)] if isinstance(scopes, list) else []
    return SignInPlace(
        issuer=str(found["issuer"]),
        authorize=authorize,
        token=token,
        register=str(register) if register else None,
        scopes=tuple(each for each in asked if _SCOPE.fullmatch(each))[:_MAX_SCOPES],
        resource=resource,
        names_itself=found.get("authorization_response_iss_parameter_supported") is True,
        # What the standard says of one that doesn't
        methods=tuple(map(str, methods)) if isinstance(methods, list) else ("client_secret_basic",),
    )


def _origin(url: httpx2.URL) -> str:
    return f"{url.scheme}://{url.netloc.decode('ascii')}"
