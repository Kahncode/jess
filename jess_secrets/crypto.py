"""
XChaCha20-Poly1305 with associated data, from PyNaCl, with a random nonce per value (tech §6.1).

Each value is bound to its row: the associated data is `(vault version, user, connection, secret id, kind)`, so a value
copied into another row or connection fails to decrypt. The key check is bound to the vault version alone.
"""

import json
from uuid import UUID

from nacl import bindings, utils
from nacl.exceptions import CryptoError

KEY_BYTES = bindings.crypto_aead_xchacha20poly1305_ietf_KEYBYTES
NONCE_BYTES = bindings.crypto_aead_xchacha20poly1305_ietf_NPUBBYTES


class UnsealError(Exception):
    """The value doesn't decrypt: another key, another row's associated data, or damaged bytes."""


def new_key() -> bytes:
    return utils.random(KEY_BYTES)


def seal(key: bytes, plaintext: bytes, associated: bytes) -> tuple[bytes, bytes]:
    """The nonce, new for every value, and the ciphertext with its tag."""
    nonce = utils.random(NONCE_BYTES)
    return nonce, bindings.crypto_aead_xchacha20poly1305_ietf_encrypt(plaintext, associated, nonce, key)


def unseal(key: bytes, nonce: bytes, ciphertext: bytes, associated: bytes) -> bytes:
    try:
        return bindings.crypto_aead_xchacha20poly1305_ietf_decrypt(ciphertext, associated, nonce, key)
    except CryptoError, ValueError, TypeError:
        # A nonce of the wrong length is a ValueError, a column of the wrong type a TypeError: damaged bytes too
        raise UnsealError from None


def secret_data(version: int, user: UUID, connection: str, secret_id: UUID, kind: str) -> bytes:
    """A secret's associated data. JSON keeps the fields apart, whatever they hold."""
    return _encode(["secret", version, str(user), connection, str(secret_id), kind])


def key_check_data(version: int) -> bytes:
    return _encode(["key-check", version])


def _encode(fields: list[str | int]) -> bytes:
    return json.dumps(fields, separators=(",", ":")).encode()
