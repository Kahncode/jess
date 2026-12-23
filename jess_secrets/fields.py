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
from jess_secrets.vault import Vault
from shared.secrets_contract import MAX_VALUE_BYTES, OpenedField, SecretDetails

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
class _Open:
    purpose: NewSecret | NewValue
    until: float


def _hashed(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


class Fields:
    def __init__(self, vault: Vault, clock: Callable[[], float] = time.monotonic) -> None:
        self._vault = vault
        self._clock = clock
        self._open: dict[bytes, _Open] = {}
        # Values are saved in threads: a field taken out never comes back
        self._lock = threading.Lock()

    def open(self, purpose: NewSecret | NewValue) -> OpenedField:
        self._vault.check_open()
        if isinstance(purpose, NewValue):
            self._vault.check_owner(purpose.secret_id, purpose.user)
        now, token = self._clock(), secrets.token_urlsafe(32)
        with self._lock:
            kept = [(key, field) for key, field in self._open.items() if field.until > now]
            self._open = dict(kept[-(_MAX_OPEN - 1) :])
            self._open[_hashed(token)] = _Open(purpose, now + FIELD_SECONDS)
        return OpenedField(token=token, seconds=FIELD_SECONDS)

    def save(self, token: str, content: bytes) -> UUID:
        """Put the value in the vault and close the field. Return the secret's id. What isn't text leaves it open."""
        value = _text(content)
        # Taken out before the vault writes: of two values sent at once, one is saved
        with self._lock:
            field = self._open.pop(_hashed(token), None)
        if field is None or field.until <= self._clock():
            raise FieldClosedError
        purpose = field.purpose
        if isinstance(purpose, NewSecret):
            return self._vault.store(
                user=purpose.user, details=purpose.details, value=value, secret_id=purpose.secret_id
            )
        self._vault.replace(purpose.secret_id, value, user=purpose.user, expires_at=purpose.expires_at)
        return purpose.secret_id


def _text(content: bytes) -> str:
    try:
        value = content.decode()
    except UnicodeDecodeError:
        raise InvalidValueError from None
    if not value.strip() or len(content) > MAX_VALUE_BYTES:
        raise InvalidValueError
    return value
