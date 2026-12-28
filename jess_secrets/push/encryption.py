"""
A payload encrypted for one device (RFC 8291), in the one record of RFC 8188: the push service can't read it.

Every payload has a key pair and a salt of its own. The device finds the public half at the start of the record.
"""

import os

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from jess_secrets.push.key import point
from shared.push_contract import Subscription, to_bytes

ENCODING = "aes128gcm"
_RECORD_BYTES = 4096
_SALT_BYTES = 16
# After the payload: this is the last record
_LAST = b"\x02"


def encrypt(payload: bytes, device: Subscription) -> bytes:
    theirs, ours = to_bytes(device.p256dh), ec.generate_private_key(ec.SECP256R1())
    agreed = ours.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
    secret = _derived(agreed, to_bytes(device.auth), b"WebPush: info\0" + theirs + point(ours), 32)
    salt = os.urandom(_SALT_BYTES)
    key = _derived(secret, salt, b"Content-Encoding: aes128gcm\0", 16)
    nonce = _derived(secret, salt, b"Content-Encoding: nonce\0", 12)
    header = salt + _RECORD_BYTES.to_bytes(4) + len(point(ours)).to_bytes(1) + point(ours)
    return header + AESGCM(key).encrypt(nonce, payload + _LAST, None)


def _derived(secret: bytes, salt: bytes, info: bytes, length: int) -> bytes:
    return HKDF(SHA256(), length, salt, info).derive(secret)
