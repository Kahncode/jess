"""
The VAPID key (RFC 8292): the push services take a device's notifications from whoever has it, and from nobody else.

Its value in the vault starts with `FORM`, so that `jess doctor --security` recognises one anywhere else.
"""

import json
from datetime import datetime, timedelta

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

from shared.push_contract import to_bytes, to_text

FORM = "jess-push-"
# Whom a push service may write to about these notifications: the project, never you
CONTACT = "https://github.com/Kahncode/jess"
# A push service refuses more than a day
_LASTS = timedelta(hours=12)
_KEY_BYTES = 32
_POINT = (serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def new_value() -> str:
    private = ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value
    return FORM + to_text(private.to_bytes(_KEY_BYTES))


def point(key: ec.EllipticCurvePrivateKey) -> bytes:
    """The public half, as Web Push writes it."""
    return key.public_key().public_bytes(*_POINT)


class VapidKey:
    def __init__(self, value: str) -> None:
        private = int.from_bytes(to_bytes(value.removeprefix(FORM)))
        self._key = ec.derive_private_key(private, ec.SECP256R1())
        self.public = to_text(point(self._key))

    def authorization(self, audience: str, now: datetime) -> str:
        """The header that signs a request to one push service, and is good there only."""
        claims = {"aud": audience, "exp": int((now + _LASTS).timestamp()), "sub": CONTACT}
        signed = ".".join(to_text(json.dumps(part).encode()) for part in ({"typ": "JWT", "alg": "ES256"}, claims))
        r, s = decode_dss_signature(self._key.sign(signed.encode(), ec.ECDSA(hashes.SHA256())))
        signature = to_text(r.to_bytes(_KEY_BYTES) + s.to_bytes(_KEY_BYTES))
        return f"vapid t={signed}.{signature}, k={self.public}"
