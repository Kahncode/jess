"""
Google's side of signing in (tech §5.1): its address, the exchange of a code, and the refresh of a token.

Every failure is one of `SignInError`'s, or `NoAnswerError`. Google's words are never logged or passed on: they may
quote what was sent.
"""

import base64
import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import httpx2

from jess_secrets.errors import NoAnswerError, VaultError
from jess_secrets.google import permissions
from shared.core.logging import get_logger
from shared.sign_in_contract import OAuthClient, Permission, SignInRefusal, StartSignIn

ADDRESS = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_HOST = "oauth2.googleapis.com"  # noqa: S105 - a host
_TOKEN_ADDRESS = f"https://{TOKEN_HOST}/token"
_ISSUERS = frozenset({"https://accounts.google.com", "accounts.google.com"})
_TIMEOUT_SECONDS = 20
_BUSY = 429
_REFUSALS = {
    "invalid_grant": SignInRefusal.ENDED,
    "invalid_client": SignInRefusal.CLIENT_REFUSED,
    "unauthorized_client": SignInRefusal.CLIENT_REFUSED,
    "deleted_client": SignInRefusal.CLIENT_REFUSED,
    "admin_policy_enforced": SignInRefusal.ORGANIZATION,
    "org_internal": SignInRefusal.ORGANIZATION,
    "access_denied": SignInRefusal.CANCELLED,
}


class SignInError(VaultError):
    """A sign-in, or a request with one, refused. `connection`: whose, once it is known."""

    def __init__(self, refusal: SignInRefusal, connection: str | None = None) -> None:
        super().__init__(refusal.value)
        self.refusal = refusal
        self.connection = connection


@dataclass(frozen=True)
class Access:
    token: str = field(repr=False)
    seconds: int


@dataclass(frozen=True)
class Code:
    """What the redirect brought, with what its sign-in started with."""

    code: str = field(repr=False)
    verifier: str = field(repr=False)
    redirect: str


@dataclass(frozen=True)
class Exchanged:
    refresh_token: str = field(repr=False)
    access: Access
    account_id: str
    granted: list[Permission]
    # All of it, in Google's own names
    scopes: frozenset[str]
    # A permission that sends mail is among them, asked for or not
    lets_send: bool
    # How long the sign-in lasts, for access given for a time only
    lasts_seconds: int | None


def refusal_of(error: str) -> SignInRefusal:
    return _REFUSALS.get(error, SignInRefusal.SIGN_IN_REFUSED)


def sign_in_address(  # noqa: PLR0913 - what the address carries
    client: OAuthClient, asked: StartSignIn, *, redirect: str, state: str, verifier: str, at: str = ADDRESS
) -> httpx2.URL:
    """Where the browser goes: `at`, Google's own page. `consent` each time: Google gives a refresh token only when it asks."""
    account_id = asked.expected
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    parameters = {
        "client_id": client.client_id,
        "redirect_uri": redirect,
        "response_type": "code",
        "scope": permissions.asked(asked.adds or asked.asked),
        "access_type": "offline",
        "prompt": "consent" if account_id else "consent select_account",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    if asked.adds:
        # The new sign-in also has all that was ever granted to the project, without asking for it again
        parameters["include_granted_scopes"] = "true"
    if account_id:
        parameters["login_hint"] = account_id
    return httpx2.URL(at, params=parameters)


async def exchange(http: httpx2.AsyncClient, client: OAuthClient, brought: Code, now: datetime) -> Exchanged:
    form = {
        "grant_type": "authorization_code",
        "code": brought.code,
        "code_verifier": brought.verifier,
        "redirect_uri": brought.redirect,
    }
    try:
        answer = await _ask(http, client, form)
    except SignInError as error:
        if error.refusal is SignInRefusal.ENDED:  # of a code: used, too old, or another sign-in's
            raise SignInError(SignInRefusal.SIGN_IN_REFUSED) from None
        raise
    lasts, scopes = answer.get("refresh_token_expires_in"), frozenset(str(answer.get("scope", "")).split())
    refresh_token = answer.get("refresh_token")
    if not isinstance(refresh_token, str) or not refresh_token:
        raise SignInError(SignInRefusal.SIGN_IN_REFUSED)
    return Exchanged(
        refresh_token=refresh_token,
        access=_access(answer),
        account_id=_account_id(answer.get("id_token"), client, now),
        granted=permissions.granted(scopes),
        scopes=scopes,
        lets_send=permissions.lets_send(scopes),
        lasts_seconds=lasts if isinstance(lasts, int) and lasts > 0 else None,
    )


async def refresh(http: httpx2.AsyncClient, client: OAuthClient, refresh_token: str) -> Access:
    return _access(await _ask(http, client, {"grant_type": "refresh_token", "refresh_token": refresh_token}))


async def _ask(http: httpx2.AsyncClient, client: OAuthClient, form: dict[str, str]) -> dict[str, Any]:
    secrets = {"client_id": client.client_id, "client_secret": client.client_secret}
    try:
        response = await http.post(_TOKEN_ADDRESS, data=form | secrets, timeout=_TIMEOUT_SECONDS)
        answer = response.json()
    except (httpx2.HTTPError, ValueError) as error:
        # The error's name only: its words may quote the request
        get_logger().warning("No answer from Google's sign-in", error=type(error).__name__)
        raise NoAnswerError from None
    if response.is_success and isinstance(answer, dict):
        return answer
    if response.is_server_error or response.status_code == _BUSY or not isinstance(answer, dict):
        raise NoAnswerError
    refusal = refusal_of(str(answer.get("error")))
    get_logger().warning("Google refused a sign-in's token", refusal=refusal)
    raise SignInError(refusal)


def _access(answer: dict[str, Any]) -> Access:
    token, seconds = answer.get("access_token"), answer.get("expires_in")
    if not isinstance(token, str) or not token.isascii() or not token or not isinstance(seconds, int):
        raise NoAnswerError
    return Access(token, seconds)


def _account_id(id_token: object, client: OAuthClient, now: datetime) -> str:
    """
    The account's stable id, from the ID token's `sub`.

    Its signature needs no check: it comes from Google itself, over TLS, in the answer to our request (OpenID Connect
    Core, 3.1.3.7). That it was made for this app and is still good is checked.
    """
    try:
        payload = str(id_token).split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        good = claims["iss"] in _ISSUERS and claims["aud"] == client.client_id and int(claims["exp"]) > now.timestamp()
        account_id = claims["sub"]
    except IndexError, KeyError, TypeError, ValueError:
        good, account_id = False, None
    if not good or not isinstance(account_id, str) or not account_id:
        raise SignInError(SignInRefusal.SIGN_IN_REFUSED)
    return account_id
