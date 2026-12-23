"""
What `jess` and the `secrets` container say to each other (tech §1.5, §6.1), typed once for both.

A value is in none of these: it goes in through a secure field's one-time path, as the request's bytes, and never comes
back out. What `secrets` did with a secret (`SecretEvent`) waits in the vault until `jess` recorded it in the inventory
and in Activity, so neither misses a change or a use, whichever of the two stopped in between.
"""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Base64Bytes, BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

# 64 KiB is more than a token, a key or a login as JSON needs
MAX_VALUE_BYTES = 64 * 1024
VALUE_MEDIA_TYPE = "application/octet-stream"
# How many events `secrets` answers at once
EVENTS_PAGE = 100


class Kind(StrEnum):
    """What a secret is (tech §6.1). Part of its associated data: never rename one."""

    OAUTH_TOKEN = "oauth_token"  # noqa: S105 - a kind's name
    API_KEY = "api_key"
    WEBSITE_LOGIN = "website_login"
    CARD = "card"
    BOT_TOKEN = "bot_token"  # noqa: S105
    HEARTBEAT_URL = "heartbeat_url"
    BUCKET_KEY = "bucket_key"


def _lower(value: object) -> object:
    return value.lower() if isinstance(value, str) else value


# A connection's id, as `jess` names it: plain, so it reads the same in the associated data and in the logs
Connection = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9._:-]{0,127}$")]
# A host a secret may go to, exactly: no scheme, no path, no wildcard; a port only when it isn't HTTPS's own
Host = Annotated[
    str,
    BeforeValidator(_lower),
    StringConstraints(pattern=r"^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?(:[1-9][0-9]{0,4})?$"),
]
# What `jess` can't record must be refused before the vault saves the secret: its event would fail forever, and every one
# after it would wait. So no control character (PostgreSQL stores no NUL), and no expiry at the ends of the calendar.
_NO_CONTROLS = r"^[^\x00-\x1f\x7f-\x9f]*$"


def _text(max_length: int) -> StringConstraints:
    return StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length, pattern=_NO_CONTROLS)


Line = Annotated[str, _text(200)]
Expiry = Annotated[AwareDatetime, Field(ge=datetime(2000, 1, 1, tzinfo=UTC), lt=datetime(9999, 1, 1, tzinfo=UTC))]


class _Data(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SecretDetails(_Data):
    """Everything the inventory holds of a secret but its value and its dates (tech §6.1)."""

    name: Annotated[str, _text(80)]
    # What it is for, in plain words: "For my models"
    purpose: Line
    kind: Kind
    # Who may use it: a connection or, for a secret of none, the part of Jess that does, such as `backups`
    connection: Connection
    # It belongs to no connection: Settings lists it under Keys and logins (features §18b)
    standalone: bool
    space_id: UUID | None = None
    scopes: Annotated[list[Line], Field(max_length=100)] = []
    # The only places it may be sent; none: nowhere
    allowed_hosts: Annotated[list[Host], Field(max_length=50)] = []
    expires_at: Expiry | None = None
    # How to get it again: "OpenRouter, Keys, Create key"
    get_again: Annotated[str, _text(500)]


class OpenField(_Data):
    """A secure field for a new secret, or, with its `id`, for one the inventory knows and the vault lost."""

    user: UUID
    secret: SecretDetails
    id: UUID | None = None


class OpenReplacement(_Data):
    """A secure field for a new value of a secret there is; the old value's expiry goes with it."""

    user: UUID
    expires_at: Expiry | None = None


class OpenedField(_Data):
    # One value goes through it, once, within `seconds`
    token: str
    seconds: int


class Saved(_Data):
    id: UUID


class Held(_Data):
    """A secret the vault holds, and when its value was last saved: how `jess` finds the ones it lost."""

    id: UUID
    saved_at: AwareDatetime


class Added(_Data):
    what: Literal["added"] = "added"
    secret: SecretDetails


class Replaced(_Data):
    what: Literal["replaced"] = "replaced"
    expires_at: Expiry | None


class Removed(_Data):
    what: Literal["removed"] = "removed"


class Used(_Data):
    """A request sent with the secret: by which connection, in which run, to which host."""

    what: Literal["used"] = "used"
    connection: Connection
    run: UUID | None
    host: str


type Happened = Annotated[Added | Replaced | Removed | Used, Field(discriminator="what")]


class SecretEvent(_Data):
    """What happened to a secret, in order (`seq`). `id` is also its entry's in Activity, so it is recorded once."""

    seq: int
    id: UUID
    user: UUID
    secret_id: UUID
    at: AwareDatetime
    happened: Happened


CODE_LENGTH = 6


class Bucket(_Data):
    """
    The backup bucket, as the value of its secret (`Kind.BUCKET_KEY`), in JSON: one value goes through a secure field.

    The recovery kit holds it whole: the key alone doesn't say where the backups are.
    """

    address: Line
    name: Line
    key_id: Line
    key: Line


class RecoveryKit(_Data):
    """The current version of the recovery kit, never what it holds (tech §2.8)."""

    version: int
    # When what it holds last changed
    made_at: AwareDatetime
    # When its check code was typed; None: not saved yet
    saved_at: AwareDatetime | None


# As typed: letters, whatever their case
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]


class CheckCode(_Data):
    check_code: Code


class ForwardRequest(_Data):
    """A request the broker sends for a connection, with its secret in one header: `<prefix><value>`."""

    user: UUID
    connection: Connection
    secret_id: UUID
    # The run it is for, None outside one
    run: UUID | None = None
    method: Literal["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"]
    url: Annotated[str, StringConstraints(max_length=8192)]
    headers: dict[str, str] = {}
    body: Base64Bytes = b""
    secret_header: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{1,64}$")] = "Authorization"  # noqa: S105 - a header
    secret_prefix: Annotated[str, StringConstraints(pattern=r"^[A-Za-z ]{0,32}$")] = "Bearer "  # noqa: S105


class ForwardResponse(_Data):
    status: int
    headers: list[tuple[str, str]]
    body: Base64Bytes
