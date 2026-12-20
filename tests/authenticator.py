"""
A virtual authenticator, as CI's browser would have: it creates passkeys and answers challenges like a real one.

One P-256 key per passkey, `none` attestation, the user present and verified, and a signature counter. It writes the
origin it is told into what it signs, so a test can answer as another site would.
"""

import hashlib
import json
import secrets
from base64 import urlsafe_b64decode, urlsafe_b64encode
from dataclasses import dataclass, field
from typing import Any

import cbor2
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

# Flags of the authenticator data: user present, user verified, attested credential data
_PRESENT, _VERIFIED, _ATTESTED = 0x01, 0x04, 0x40
_ES256 = -7


def b64(data: bytes) -> str:
    return urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    return urlsafe_b64decode(text + "=" * (-len(text) % 4))


@dataclass
class _Passkey:
    key: ec.EllipticCurvePrivateKey
    user_handle: bytes
    count: int = 0


@dataclass
class Authenticator:
    passkeys: dict[bytes, _Passkey] = field(default_factory=dict)

    def create(self, options: dict[str, Any], origin: str) -> dict[str, Any]:
        """Answer `navigator.credentials.create()` with these options, as the page at `origin`."""
        key = ec.generate_private_key(ec.SECP256R1())
        credential_id = secrets.token_bytes(32)
        self.passkeys[credential_id] = _Passkey(key, unb64(options["user"]["id"]))
        numbers = key.public_key().public_numbers()
        public_key = cbor2.dumps(
            {1: 2, 3: _ES256, -1: 1, -2: numbers.x.to_bytes(32, "big"), -3: numbers.y.to_bytes(32, "big")}
        )
        attested = bytes(16) + len(credential_id).to_bytes(2, "big") + credential_id + public_key
        data = self._data(options["rp"]["id"], _PRESENT | _VERIFIED | _ATTESTED, 0) + attested
        client = self._client("webauthn.create", options["challenge"], origin)
        attestation = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": data})
        return {
            "id": b64(credential_id),
            "rawId": b64(credential_id),
            "type": "public-key",
            "response": {
                "clientDataJSON": b64(client),
                "attestationObject": b64(attestation),
                "transports": ["internal"],
            },
            "clientExtensionResults": {},
        }

    def get(self, options: dict[str, Any], origin: str, credential_id: bytes | None = None) -> dict[str, Any]:
        """Answer `navigator.credentials.get()` with a passkey, the first one by default, as the page at `origin`."""
        credential_id = credential_id or next(iter(self.passkeys))
        passkey = self.passkeys[credential_id]
        passkey.count += 1
        data = self._data(options["rpId"], _PRESENT | _VERIFIED, passkey.count)
        client = self._client("webauthn.get", options["challenge"], origin)
        signature = passkey.key.sign(data + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return {
            "id": b64(credential_id),
            "rawId": b64(credential_id),
            "type": "public-key",
            "response": {
                "clientDataJSON": b64(client),
                "authenticatorData": b64(data),
                "signature": b64(signature),
                "userHandle": b64(passkey.user_handle),
            },
            "clientExtensionResults": {},
        }

    def to_json(self) -> str:
        """Its passkeys, private keys included: for a test's own temporary file only."""
        return json.dumps(
            {
                b64(credential_id): {
                    "key": passkey.key.private_bytes(
                        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
                    ).decode(),
                    "user_handle": b64(passkey.user_handle),
                    "count": passkey.count,
                }
                for credential_id, passkey in self.passkeys.items()
            }
        )

    @classmethod
    def from_json(cls, text: str) -> Authenticator:
        passkeys = {}
        for credential_id, saved in json.loads(text).items():
            key = serialization.load_pem_private_key(saved["key"].encode(), password=None)
            assert isinstance(key, ec.EllipticCurvePrivateKey)
            passkeys[unb64(credential_id)] = _Passkey(key, unb64(saved["user_handle"]), saved["count"])
        return cls(passkeys)

    @staticmethod
    def _data(rp_id: str, flags: int, count: int) -> bytes:
        return hashlib.sha256(rp_id.encode()).digest() + bytes([flags]) + count.to_bytes(4, "big")

    @staticmethod
    def _client(kind: str, challenge: str, origin: str) -> bytes:
        return json.dumps({"type": kind, "challenge": challenge, "origin": origin, "crossOrigin": False}).encode()
