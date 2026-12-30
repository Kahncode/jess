"""
Secure fields (features §18b): a one-time path for one value, from the page to the vault.

`jess` asks for a field, saying what the secret is, and passes the page's bytes on to it unread: the value goes to the
vault, and `jess` learns only which secret was saved. A field works once, for ten minutes; they live in memory, so a
restart forgets them and the page asks for another. Only a token's hash is kept.
"""

import hashlib
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from pydantic import AwareDatetime

from jess_secrets.errors import InvalidValueError, VaultError
from jess_secrets.mcp.sign_ins import NewApp
from jess_secrets.vault import Vault
from shared.secrets_contract import MAX_VALUE_BYTES, Kind, OpenedField, SecretDetails
from shared.sign_in_contract import AccountRef

FIELD_SECONDS = 600
# More open at once than one person types into: the oldest goes
_MAX_OPEN = 50


class FieldClosedError(VaultError):
    """No such field: used already, too old, or never opened."""


@dataclass(frozen=True)
class NewSecret:
    user: UUID
    details: SecretDetails
    # The one it had in a vault that was lost
    secret_id: UUID | None = None


@dataclass(frozen=True)
class NewValue:
    user: UUID
    secret_id: UUID
    expires_at: AwareDatetime | None


@dataclass(frozen=True)
class NewSetup:
    """The backup bucket or the Maps key: tested before it is saved, so no other field takes one."""

    user: UUID
    kind: Kind
    # The one it had in a vault that was lost
    secret_id: UUID | None = None


@dataclass(frozen=True)
class NewClient:
    """The client ID and secret of a connection's app (`jess_secrets.google.sign_ins`)."""

    account: AccountRef
    # The one it had in a vault that was lost
    secret_id: UUID | None = None


@dataclass(frozen=True)
class NewHomeKey:
    """A key of Tailscale's, handed to `home-exit` and never kept (`jess_secrets.home_exit`)."""

    user: UUID


type Purpose = NewSecret | NewValue | NewSetup | NewClient | NewApp | NewHomeKey

# Each saved by its own setup alone, once it passed its test (`jess_secrets.bucket`, `jess_secrets.google.maps`)
# or by signing in (`jess_secrets.google.sign_ins`, `jess_secrets.mcp.sign_ins`): never typed into another field
OWN_SETUP = frozenset({Kind.BUCKET_KEY, Kind.MAPS_KEY, Kind.OAUTH_CLIENT, Kind.OAUTH_TOKEN})


@dataclass(frozen=True)
class _Open:
    purpose: Purpose
    until: float


def _hashed(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


class Fields:
    def __init__(self, vault: Vault, clock: Callable[[], float] = time.monotonic) -> None:
        self.vault = vault
        self._clock = clock
        self._open: dict[bytes, _Open] = {}
        # Values are saved in threads: a field taken out never comes back
        self._lock = threading.Lock()

    def open(self, purpose: Purpose) -> OpenedField:
        self.vault.check_open()
        if isinstance(purpose, NewValue):
            self.vault.check_owner(purpose.secret_id, purpose.user)
        if self._skips_its_setup(purpose):
            raise InvalidValueError
        now, token = self._clock(), secrets.token_urlsafe(32)
        with self._lock:
            kept = [(key, field) for key, field in self._open.items() if field.until > now]
            self._open = dict(kept[-(_MAX_OPEN - 1) :])
            self._open[_hashed(token)] = _Open(purpose, now + FIELD_SECONDS)
        return OpenedField(token=token, seconds=FIELD_SECONDS)

    def _skips_its_setup(self, purpose: Purpose) -> bool:
        if isinstance(purpose, NewValue):
            return any(purpose.secret_id in self.vault.ids(purpose.user, kind) for kind in OWN_SETUP)
        return isinstance(purpose, NewSecret) and purpose.details.kind in OWN_SETUP

    def take(self, token: str, content: bytes) -> tuple[Purpose, str]:
        """Close the field, and give what its value is for. What isn't text leaves it open."""
        value = _text(content)
        # Taken out before the vault writes: of two values sent at once, one is saved
        with self._lock:
            field = self._open.pop(_hashed(token), None)
        if field is None or field.until <= self._clock():
            raise FieldClosedError
        return field.purpose, value

    def forget(self, connection: str) -> None:
        """Close the fields open for a connection: it was removed."""
        with self._lock:
            self._open = {
                key: field for key, field in self._open.items() if _connection_of(field.purpose) != connection
            }

    def save(self, purpose: NewSecret | NewValue, value: str) -> UUID:
        """Put the value in the vault. The secret's id."""
        if isinstance(purpose, NewSecret):
            return self.vault.store(
                user=purpose.user, details=purpose.details, value=value, secret_id=purpose.secret_id
            )
        self.vault.replace(purpose.secret_id, value, user=purpose.user, expires_at=purpose.expires_at)
        return purpose.secret_id


def _connection_of(purpose: Purpose) -> str | None:
    if isinstance(purpose, NewSecret):
        return purpose.details.connection
    return purpose.account.connection if isinstance(purpose, NewClient | NewApp) else None


def _text(content: bytes) -> str:
    try:
        value = content.decode()
    except UnicodeDecodeError:
        raise InvalidValueError from None
    if not value.strip() or len(content) > MAX_VALUE_BYTES:
        raise InvalidValueError
    return value
