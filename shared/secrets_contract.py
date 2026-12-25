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
    BUCKET_KEY = "bucket_key"
    MAPS_KEY = "maps_key"
    OAUTH_CLIENT = "oauth_client"  # an app's client ID and secret (`shared.sign_in_contract`)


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
# It goes into a header as it is: visible ASCII only
KeyText = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[\x21-\x7e]{1,500}$")]
Expiry = Annotated[AwareDatetime, Field(ge=datetime(2000, 1, 1, tzinfo=UTC), lt=datetime(9999, 1, 1, tzinfo=UTC))]


class Data(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SecretDetails(Data):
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


class OpenField(Data):
    """A secure field for a new secret, or, with its `id`, for one the inventory knows and the vault lost."""

    user: UUID
    secret: SecretDetails
    id: UUID | None = None


class OpenReplacement(Data):
    """A secure field for a new value of a secret there is; the old value's expiry goes with it."""

    user: UUID
    expires_at: Expiry | None = None


class OpenedField(Data):
    # One value goes through it, once, within `seconds`
    token: str
    seconds: int


class Saved(Data):
    id: UUID


class Held(Data):
    """A secret the vault holds, and when its value was last saved: how `jess` finds the ones it lost."""

    id: UUID
    saved_at: AwareDatetime


class Added(Data):
    what: Literal["added"] = "added"
    secret: SecretDetails


class Replaced(Data):
    what: Literal["replaced"] = "replaced"
    expires_at: Expiry | None
    scopes: list[Line] | None = None  # None: as they were


class Removed(Data):
    what: Literal["removed"] = "removed"


class Used(Data):
    """A request sent with the secret: by which connection, in which run, to which host."""

    what: Literal["used"] = "used"
    connection: Connection
    run: UUID | None
    host: str


type Happened = Annotated[Added | Replaced | Removed | Used, Field(discriminator="what")]


class SecretEvent(Data):
    """What happened to a secret, in order (`seq`). `id` is also its entry's in Activity, so it is recorded once."""

    seq: int
    id: UUID
    user: UUID
    secret_id: UUID
    at: AwareDatetime
    happened: Happened


CODE_LENGTH = 6
# The bucket's lock the setup's guide asks for: `secrets` deletes no backup there younger than this (tech §2.8)
LOCK_DAYS = 30


class Bucket(Data):
    """
    The backup bucket, as the value of its secret (`Kind.BUCKET_KEY`), in JSON: one value goes through a secure field.

    The recovery kit holds it whole: the key alone doesn't say where the backups are.
    """

    # The host of its S3 API, a port with it only when it isn't HTTPS's own
    address: Host
    name: Line
    key_id: KeyText
    key: KeyText


class BucketProblem(StrEnum):
    """What the setup's test found wrong with a bucket. The app's guide names the step that fixes each (tech §5.6)."""

    NO_ANSWER = "no_answer"
    WRONG_KEY = "wrong_key"
    NO_BUCKET = "no_bucket"
    CANNOT_WRITE = "cannot_write"
    CANNOT_READ = "cannot_read"


class BucketTest(Data):
    """The check of a bucket, None once passed (tech §2.8). One that passed is saved, and no other."""

    write_read: BucketProblem | None

    @property
    def passed(self) -> bool:
        return self.write_read is None


class OpenSetup(Data):
    """
    A secure field for what is tested before it is saved: the backup bucket or the Maps key.

    It takes the place of the one there was. `id`: of the one the inventory knows and the vault lost.
    """

    user: UUID
    id: UUID | None = None


class CopyProblem(StrEnum):
    """Why the last copy to the bucket stopped."""

    # The bucket refuses the key, or what is sent
    REFUSED = "refused"
    NO_ANSWER = "no_answer"
    # A file of the local backups can't be read, or the copy's own state can't be kept
    LOCAL = "local"


class BucketView(Data):
    """The bucket, never its key, and what reached it."""

    secret_id: UUID
    address: str
    name: str
    # When everything settled on this server was last there; None: not once yet
    copied_at: AwareDatetime | None
    # What Jess put there, all of it
    size_bytes: int
    # The copy is under way
    copying: bool
    # The last copy's, None once something reached the bucket since
    problem: CopyProblem | None
    # The request that failed and what the bucket answered, for Show work
    problem_detail: str | None
    # The oldest moment the database can go back to with what is there; None: no full backup reached it yet
    since: AwareDatetime | None


class Cleanup(Data):
    """The backups in this bucket from before a moment: to count them, or to delete them after a yes."""

    user: UUID
    # The bucket asked about: once it is replaced, nothing is deleted in the new one
    secret_id: UUID
    before: AwareDatetime


class OldBackups(Data):
    """What a cleanup would delete, and by how much what is there grows in a week."""

    count: int
    size_bytes: int
    weekly_bytes: int


class CleanupView(Data):
    # Still deleting: ask again later
    running: bool
    # Why it stopped; None once all are gone
    problem: CopyProblem | None


class RecoveryKit(Data):
    """The current version of the recovery kit, never what it holds (tech §2.8)."""

    version: int
    # When what it holds last changed
    made_at: AwareDatetime
    # When its check code was typed; None: not saved yet
    saved_at: AwareDatetime | None


# As typed: letters, whatever their case
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]


class CheckCode(Data):
    check_code: Code


# The `error` code of a request for a run whose token isn't current
RUN_REVOKED = "run_revoked"
FenceToken = Annotated[int, Field(ge=1)]


class RunLease(Data):
    """The run a request is for, with its fence token and when its lease ends (tech §1.5)."""

    run: UUID
    token: FenceToken
    expires_at: AwareDatetime


class RevokeRun(Data):
    """The run was stopped: `secrets` can't read the database, so `jess` tells it. This token and older ones are void."""

    run: UUID
    token: FenceToken


class ForwardRequest(Data):
    """A request the broker sends for a connection, with its secret in one header: `<prefix><value>`."""

    user: UUID
    connection: Connection
    secret_id: UUID
    # The run it is for, None outside one. Refused once its lease expired or was revoked
    run: RunLease | None = None
    method: Literal["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"]
    url: Annotated[str, StringConstraints(max_length=8192)]
    headers: dict[str, str] = {}
    body: Base64Bytes = b""
    secret_header: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{1,64}$")] = "Authorization"  # noqa: S105 - a header
    secret_prefix: Annotated[str, StringConstraints(pattern=r"^[A-Za-z ]{0,32}$")] = "Bearer "  # noqa: S105


class ForwardResponse(Data):
    status: int
    headers: list[tuple[str, str]]
    body: Base64Bytes
