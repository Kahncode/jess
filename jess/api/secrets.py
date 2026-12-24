"""
`/api/secrets` and `/api/secure-fields`: the vault's inventory, and the way in for a value (features §18b, tech §6.1).

A value is posted to a secure field, a one-time path the vault opened, as the request's bytes: this passes them on
unread, outside idempotency keys, which would keep a hash of them. No route answers with a value: Jess has none.
"""

import contextlib
from http import HTTPStatus
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Path, Request
from pydantic import BaseModel, ConfigDict

from jess.api.dependencies import Session
from jess.api.guard import USER_STATE, relayed
from jess.api.web_app import API_PREFIX
from jess.api.written import Written
from jess.commands.secrets.client import (
    InvalidValueError,
    SecretNotFoundError,
    SecretsClient,
    SecretsUnavailableError,
    VaultCannotOpenError,
)
from jess.commands.secrets.inventory import SecretView, list_secrets, read_secret
from jess.commands.secrets.reconnect import forget_lost, try_secret
from jess.commands.secrets.recording import record_secret_events
from jess.db.database import Database
from jess.db.pause import refuse_while_read_only
from jess.db.user import require_user
from shared.heartbeat_contract import HeartbeatTest
from shared.maps_contract import MapsKeyTest
from shared.secrets_contract import (
    MAX_VALUE_BYTES,
    VALUE_MEDIA_TYPE,
    BucketTest,
    Expiry,
    Kind,
    OpenedField,
    SecretDetails,
)

router = APIRouter(tags=["secrets"])
_FIELDS = "/secure-fields"
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such secret"},
    HTTPStatus.SERVICE_UNAVAILABLE: {"description": "The vault doesn't answer, or can't be opened"},
}
_NOT_BACK: dict[int | str, dict[str, Any]] = {
    HTTPStatus.CONFLICT: {"description": "`no_test`: nothing here can test it"},
    HTTPStatus.UNPROCESSABLE_CONTENT: {"description": "`key_refused`: the service refused it"},
    HTTPStatus.BAD_GATEWAY: {"description": "`no_answer`: the service didn't answer"},
}
_VALUE_BODY = {
    "requestBody": {
        "required": True,
        "content": {VALUE_MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}}},
    }
}
Token = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,100}$")]


class NewValue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # When the new value stops working, if known
    expires_at: Expiry | None = None


class SecureField(BaseModel):
    """Where to post the value: once, within `seconds`."""

    path: str
    seconds: int

    @classmethod
    def of(cls, field: OpenedField) -> SecureField:
        return cls(path=f"{API_PREFIX}{_FIELDS}/{field.token}", seconds=field.seconds)


class BucketRefused(BaseModel):
    """The backup bucket typed into its field failed its test: what each check found. It wasn't saved."""

    error: Literal["bucket_refused"]
    detail: str
    test: BucketTest


class HeartbeatRefused(BaseModel):
    """A test ping to the addresses typed into their field didn't arrive: which one, and why. Neither was saved."""

    error: Literal["heartbeat_refused"]
    detail: str
    test: HeartbeatTest


class MapsKeyRefused(BaseModel):
    """The Google Maps key typed into its field failed its test: what is missing. It wasn't saved."""

    error: Literal["maps_key_refused"]
    detail: str
    test: MapsKeyTest


_TEST_FAILED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.UNPROCESSABLE_CONTENT: {
        "model": BucketRefused | HeartbeatRefused | MapsKeyRefused,
        "description": "Refused: `bucket_refused`, `heartbeat_refused`, `maps_key_refused`, or `invalid_value`, with no test",
    }
}
# Tested before they are saved, so one that was lost is back at once
_TESTED = frozenset({Kind.BUCKET_KEY, Kind.HEARTBEAT_URL, Kind.MAPS_KEY})


def _client(request: Request) -> SecretsClient:
    return request.app.state.secrets


class VaultView(BaseModel):
    # `cannot_open`: its keys are to bring back, in a new vault started on the server. `unavailable`: it doesn't answer
    state: Literal["open", "cannot_open", "unavailable"]


@router.get("/vault")
async def get_vault(request: Request) -> VaultView:
    """Whether the vault can be opened (tech §2.8, level 4)."""
    try:
        await _client(request).recovery_kit()
    except VaultCannotOpenError:
        return VaultView(state="cannot_open")
    except SecretsUnavailableError:
        return VaultView(state="unavailable")
    return VaultView(state="open")


@router.get("/secrets")
async def get_secrets(session: Session) -> list[SecretView]:
    """Every secret, the oldest first: what it is, never its value."""
    return await list_secrets(session)


@router.post("/secrets/fields", responses=_REFUSED)
async def open_field(request: Request, session: Session, body: SecretDetails) -> SecureField:
    """Open a secure field for a new secret, which is saved once its value is posted there."""
    return SecureField.of(await _client(request).open_field(await require_user(session), body))


@router.post("/secrets/{secret_id}/fields", responses=_REFUSED)
async def open_replacement(request: Request, session: Session, secret_id: UUID, body: NewValue) -> SecureField:
    """Open a secure field for a secret's new value, one the vault lost included. It keeps its connection and hosts."""
    user_id, client = await require_user(session), _client(request)
    try:
        return SecureField.of(await client.open_replacement(user_id, secret_id, body.expires_at))
    except SecretNotFoundError:
        secret = await read_secret(session, secret_id)
        if not secret.waiting:
            raise
    details = secret.model_dump(include=set(SecretDetails.model_fields)) | {"expires_at": body.expires_at}
    return SecureField.of(await client.open_field(user_id, SecretDetails.model_validate(details), secret_id))


@router.post("/secrets/{secret_id}/try", responses=_REFUSED | _NOT_BACK)
async def try_again(request: Request, session: Session, secret_id: UUID) -> Written[SecretView]:
    """Try a secret that was missing with one request to its service: once it works, what needs it runs again."""
    await refuse_while_read_only(session)
    return Written(change_set_id=None, value=await try_secret(session, _client(request), secret_id))


@router.delete("/secrets/{secret_id}", responses=_REFUSED)
async def delete_secret(request: Request, session: Session, secret_id: UUID) -> Written[None]:
    """Delete a secret from the vault. It can't be undone: the change has no `change_set_id` to undo."""
    client = _client(request)
    await read_secret(session, secret_id)
    with contextlib.suppress(SecretNotFoundError):  # deleted already by a request cut short: recorded now
        await client.delete(await require_user(session), secret_id)
    await record_secret_events(session, client)
    await forget_lost(session, secret_id)
    return Written(change_set_id=None, value=None)


@router.post(f"{_FIELDS}/{{token}}", responses=_REFUSED | _TEST_FAILED, openapi_extra=_VALUE_BODY)
@relayed
async def save_value(request: Request, token: Token) -> SecretView:
    """Save the value typed into a secure field: the body, as it is. The answer says what was saved, not the value."""
    # Checked before a byte is read: a JSON body would reach the request's log
    if request.headers.get("content-type", "").lower() != VALUE_MEDIA_TYPE:
        raise InvalidValueError
    content = await _value(request)
    database: Database = request.app.state.database
    client = _client(request)
    async with database.transaction(user_id=request.scope["state"][USER_STATE]) as session:
        await refuse_while_read_only(session)
        secret_id = await client.save(token, content)
        await record_secret_events(session, client)
        secret = await read_secret(session, secret_id)
        if secret.waiting and secret.kind in _TESTED:
            return await try_secret(session, client, secret_id)
        return secret


async def _value(request: Request) -> bytes:
    content = bytearray()
    async for chunk in request.stream():
        content += chunk
        if len(content) > MAX_VALUE_BYTES:
            raise InvalidValueError
    return bytes(content)
