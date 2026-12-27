"""Whether the vault can be opened, and why a secret is refused: nothing here holds a value."""

from enum import StrEnum


class State(StrEnum):
    OPEN = "open"
    # The "vault can't be opened" mode (tech §2.8, level 4), and why
    KEY_MISSING = "key_missing"
    WRONG_KEY = "wrong_key"
    DAMAGED = "damaged"


class VaultError(Exception):
    pass


class VaultClosedError(VaultError):
    def __init__(self, state: State) -> None:
        super().__init__(f"the vault can't be opened: {state}")
        self.state = state


class SecretNotFoundError(VaultError):
    pass


class SecretHeldError(VaultError):
    """A secret to bring back that the vault holds already: a new value replaces it instead."""


class NotBackedUpError(VaultError):
    """The vault's nightly snapshot couldn't be written: the ones before stay."""


class TooRecentError(VaultError):
    """A cleanup that reaches backups the bucket's lock may still hold: nothing is deleted."""


class InvalidValueError(VaultError):
    """Not a value: empty, too long, not text, or not what its kind holds."""


class RefusedAddressError(VaultError):
    """Not HTTPS at one of the secret's allowed hosts, or not a request its connection's allowlist holds."""


class RefusedHeaderError(VaultError):
    """A header only the broker sets."""


class RunRevokedError(VaultError):
    """The run a request is for was stopped, or its lease expired: nothing is sent."""


class EffectNotAllowedError(VaultError):
    """An effect with neither an approval's grant, unused and for exactly this, nor a rule that covers it."""


class EgressNotAllowedError(VaultError):
    """A run may not have this way out of the sandbox, or not with this key: it is given none."""


class EgressUnavailableError(VaultError):
    """The key that signs the runs' tokens isn't there: no run gets a way out."""


class NoAnswerError(VaultError):
    """The service didn't answer, or not in a form `secrets` takes."""


class NotSentError(NoAnswerError):
    """The service couldn't be reached at all, so it never got the request: it can't have acted on it or billed it."""


class WrongConnectionError(VaultError):
    """A secret asked for by another connection or user than its own: refused before it is decrypted."""


class DamagedSecretError(VaultError):
    """The key is right, as the key check shows, but this value doesn't decrypt: its row was changed or damaged."""
