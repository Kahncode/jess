"""
The keys of the places models come from (tech §4.3, §6.1): secrets of no connection, each for its place's host alone.

Unlike the Google Maps key each is tested once saved, by one request through the broker that says whether the service
takes it: the same test ticks it off the reconnect checklist. Setting up OpenRouter's also asks whether it has credit.
"""

from functools import partial
from http import HTTPStatus
from uuid import UUID

from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError
from jess.commands.models.places import ABOUT, place_key
from jess.commands.models.rests import wake_place
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.inventory import SecretView, read_secret
from jess.commands.secrets.reconnect import KeyRefusedError, lost_secret, register_test, try_secret
from jess.commands.secrets.refusals import NoAnswerError, SecretNotFoundError
from jess.db.user import require_user
from shared.forward_contract import ForwardRequest, ForwardResponse
from shared.models_contract import Place
from shared.secrets_contract import OpenedField

# What costs nothing to read, and says whether the key is taken
_TEST_PATHS = {Place.OPENROUTER: "/key", Place.OPENAI: "/models", Place.ANTHROPIC: "/v1/models"}


class NoCreditLeftError(CommandError):
    status = 422
    code = "no_credit"

    def __init__(self) -> None:
        super().__init__("OpenRouter takes this key, but the account has no credit left")


class KeyLimitReachedError(CommandError):
    status = 422
    code = "key_limit_reached"

    def __init__(self) -> None:
        super().__init__("OpenRouter takes this key, but it reached the limit it was given there")


class _Key(BaseModel):
    # What is left of the key's own limit; None: it has none
    limit_remaining: float | None = None


class _Credits(BaseModel):
    total_credits: float
    total_usage: float
    # Given by OpenRouter, apart from what was bought
    grant_credits: float = 0
    grant_usage: float = 0


class _Answer[T](BaseModel):
    data: T


async def open_key_field(session: AsyncSession, client: SecretsClient, place: Place) -> OpenedField:
    """A secure field for the place's key: in place of the one there is, or of the one the vault lost."""
    user = await require_user(session)
    if (held := await place_key(session, place)) is not None:
        return await client.open_replacement(user, held, None)
    return await client.open_field(user, ABOUT[place].details, await lost_secret(session, place.value))


async def ask_place(client: SecretsClient, user: UUID, place: Place, secret_id: UUID, path: str) -> ForwardResponse:
    """Read something of the place's, whole, with its key."""
    about = ABOUT[place]
    request = ForwardRequest(
        user=user,
        connection=place.value,
        secret_id=secret_id,
        method="GET",
        url=f"{about.api}{path}",
        headers=dict(about.headers or {}),
        secret_header=about.header,
        secret_prefix=about.prefix,
    )
    return await client.forward(request)


async def key_works(place: Place, client: SecretsClient, user: UUID, secret: SecretView) -> bool:
    """The test call: the place says whether it takes the key, and nothing is spent."""
    answer = await ask_place(client, user, place, secret.id, _TEST_PATHS[place])
    if answer.status in {HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN}:
        return False
    if answer.status != HTTPStatus.OK:
        raise NoAnswerError
    return True


_TESTS = {place: partial(key_works, place) for place in Place}
for _place, _test in _TESTS.items():
    register_test(_place.value, _test)


async def _said[T: BaseModel](
    client: SecretsClient, user: UUID, secret: SecretView, path: str, of: type[T]
) -> T | None:
    """What OpenRouter says there; None when it doesn't: an organization's credit is for its admins' keys alone."""
    answer = await ask_place(client, user, Place.OPENROUTER, secret.id, path)
    if answer.status != HTTPStatus.OK:
        return None
    try:
        return _Answer[of].model_validate_json(answer.body).data
    except ValidationError:
        return None


async def _check_credit(client: SecretsClient, user: UUID, secret: SecretView) -> None:
    """Refuse a key that can pay for nothing, when OpenRouter says so: nothing is spent to know."""
    key = await _said(client, user, secret, "/key", _Key)
    if key is not None and key.limit_remaining is not None and key.limit_remaining <= 0:
        raise KeyLimitReachedError
    held = await _said(client, user, secret, "/credits", _Credits)
    if held is not None and held.total_credits - held.total_usage + held.grant_credits - held.grant_usage <= 0:
        raise NoCreditLeftError


async def try_key(session: AsyncSession, client: SecretsClient, place: Place) -> SecretView:
    """
    Try the place's key now: once it works, its models are called again at once.

    KeyRefusedError: the place doesn't take it; SecretNotFoundError: there is none.
    """
    user = await require_user(session)
    if (held := await place_key(session, place)) is not None:
        secret = await read_secret(session, held)
        if not await key_works(place, client, user, secret):
            raise KeyRefusedError
    elif (lost := await lost_secret(session, place.value)) is not None:
        secret = await try_secret(session, client, lost)
    else:
        raise SecretNotFoundError
    if place is Place.OPENROUTER:
        await _check_credit(client, user, secret)
    await wake_place(session, place)
    return secret
