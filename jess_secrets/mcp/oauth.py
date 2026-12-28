"""
A service's side of signing in: registering Jess there, its address, the exchange of a code and the refresh of a token.

Every failure is an `McpRefusedError` or `NoAnswerError`. The service's words are never logged or passed on: they may
quote what was sent.
"""

import base64
import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Annotated, Any, Literal

import httpx2
from pydantic import AwareDatetime, Field, ValidationError

from jess_secrets.errors import NoAnswerError
from jess_secrets.mcp.discovery import SignInPlace
from jess_secrets.mcp.errors import McpRefusedError
from jess_secrets.mcp.web import ask
from shared.core.logging import get_logger
from shared.mcp_contract import AppTyped, McpRefusal, Way
from shared.secrets_contract import Data

_BUSY = 429
_MAX_TOKEN = 16 * 1024
_LONGEST = timedelta(days=3650).total_seconds()
_REFUSALS = {
    "invalid_grant": McpRefusal.ENDED,
    "invalid_client": McpRefusal.CLIENT_REFUSED,
    "unauthorized_client": McpRefusal.CLIENT_REFUSED,
    "access_denied": McpRefusal.CANCELLED,
}


class Client(Data):
    """Jess at one service, as the value of its secret (`Kind.OAUTH_CLIENT`), in JSON."""

    client_id: str
    client_secret: Annotated[str | None, Field(repr=False)] = None
    # Where it was made, and where alone it may go
    issuer: str
    token: str
    redirect: str
    method: Literal["none", "client_secret_post", "client_secret_basic"]
    # Jess registered it, rather than you
    registered: bool

    @classmethod
    def at(cls, place: SignInPlace, made: AppTyped, redirect: str, *, registered: bool) -> Client:
        if made.client_secret is None:
            method = "none"
        else:
            method = "client_secret_basic" if "client_secret_basic" in place.methods else "client_secret_post"
        return cls(
            client_id=made.client_id,
            client_secret=made.client_secret,
            issuer=place.issuer,
            token=place.token,
            redirect=redirect,
            method=method,
            registered=registered,
        )

    def is_for(self, place: SignInPlace, redirect: str) -> bool:
        return (self.issuer, self.token, self.redirect) == (place.issuer, place.token, redirect)


class Tokens(Data):
    """A sign-in, as the value of its secret (`Kind.OAUTH_TOKEN`), in JSON."""

    client_id: str
    resource: str
    access_token: Annotated[str, Field(repr=False)]
    # None: once the access token ends, so does the sign-in
    refresh_token: Annotated[str | None, Field(repr=False)]
    # None: the service didn't say
    expires_at: AwareDatetime | None


@dataclass(frozen=True)
class Code:
    code: str = field(repr=False)
    verifier: str = field(repr=False)


async def register(http: httpx2.AsyncClient, place: SignInPlace, redirect: str) -> Client:
    """Jess, registered there (RFC 7591)."""
    refused = McpRefusedError(McpRefusal.REGISTRATION_REFUSED, ways=(Way.KEY, Way.APP))
    if place.register is None:
        raise refused
    public = "none" in place.methods
    asked = {
        "client_name": "Jess",
        "redirect_uris": [redirect],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none" if public else place.methods[0],
    } | ({"scope": " ".join(place.scopes)} if place.scopes else {})
    answer, content = await ask(http, "POST", place.register, json=asked)
    if answer.is_server_error or answer.status_code == _BUSY:
        raise NoAnswerError
    if not answer.is_success or content is None:
        raise refused
    try:
        made = AppTyped(client_id=content["client_id"], client_secret=content.get("client_secret"))
    except KeyError, ValidationError:
        raise refused from None
    return Client.at(place, made, redirect, registered=True)


def sign_in_address(place: SignInPlace, client: Client, *, state: str, verifier: str) -> str:
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    parameters = {
        "client_id": client.client_id,
        "redirect_uri": client.redirect,
        "response_type": "code",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "resource": place.resource,
    }
    if place.scopes:
        parameters["scope"] = " ".join(place.scopes)
    return str(httpx2.URL(place.authorize).copy_merge_params(parameters))


async def exchange(http: httpx2.AsyncClient, client: Client, code: Code, resource: str, now: datetime) -> Tokens:
    form = {
        "grant_type": "authorization_code",
        "code": code.code,
        "code_verifier": code.verifier,
        "redirect_uri": client.redirect,
        "resource": resource,
    }
    try:
        answer = await _ask(http, client, form)
    except McpRefusedError as error:
        if error.refusal is McpRefusal.ENDED:  # of a code: used, too old, or another sign-in's
            raise McpRefusedError(McpRefusal.SIGN_IN_REFUSED) from None
        raise
    return _tokens(answer, client, resource, None, now)


async def refresh(http: httpx2.AsyncClient, client: Client, held: Tokens, now: datetime) -> Tokens:
    """New tokens; the refresh token too, where the service gives another each time."""
    if held.refresh_token is None or held.client_id != client.client_id:
        raise McpRefusedError(McpRefusal.ENDED)
    form = {"grant_type": "refresh_token", "refresh_token": held.refresh_token, "resource": held.resource}
    return _tokens(await _ask(http, client, form), client, held.resource, held.refresh_token, now)


def refusal_of(error: str) -> McpRefusal:
    return _REFUSALS.get(error, McpRefusal.SIGN_IN_REFUSED)


async def _ask(http: httpx2.AsyncClient, client: Client, form: dict[str, str]) -> dict[str, Any]:
    given: dict[str, Any] = {"data": form | {"client_id": client.client_id}, "headers": {"Accept": "application/json"}}
    if client.method == "client_secret_post":
        given["data"]["client_secret"] = client.client_secret
    if client.method == "client_secret_basic":
        # Each written as in a form first (RFC 6749, 2.3.1)
        pair = [str(httpx2.QueryParams({"a": each or ""}))[2:] for each in (client.client_id, client.client_secret)]
        given["auth"] = (pair[0], pair[1])
    answer, content = await ask(http, "POST", client.token, **given)
    if answer.is_success and content is not None and "error" not in content:
        return content
    if answer.is_server_error or answer.status_code == _BUSY or content is None:
        raise NoAnswerError
    refusal = refusal_of(str(content.get("error")))
    get_logger().warning("A service refused a sign-in's token", refusal=refusal)
    raise McpRefusedError(refusal)


def _tokens(answer: dict[str, Any], client: Client, resource: str, refresh_token: str | None, now: datetime) -> Tokens:
    token, seconds = answer.get("access_token"), answer.get("expires_in")
    renewed = answer.get("refresh_token") or refresh_token
    if str(answer.get("token_type", "bearer")).lower() != "bearer" or not _goes_in_a_header(token):
        raise McpRefusedError(McpRefusal.SIGN_IN_REFUSED)
    return Tokens(
        client_id=client.client_id,
        resource=resource,
        access_token=str(token),
        refresh_token=renewed if isinstance(renewed, str) and len(renewed) <= _MAX_TOKEN else None,
        expires_at=now + timedelta(seconds=seconds) if isinstance(seconds, int) and 0 < seconds < _LONGEST else None,
    )


def _goes_in_a_header(token: object) -> bool:
    return isinstance(token, str) and 0 < len(token) <= _MAX_TOKEN and token.isascii() and token.isprintable()
