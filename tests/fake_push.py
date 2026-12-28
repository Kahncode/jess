"""
A fake push service with the devices subscribed to it: it takes what a real one would, and decrypts it as they would.

Invented devices alone. `tests/fake_push_server.py` serves it over HTTP for the end-to-end tests' stack.
"""

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any

import httpx2
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from shared.push_contract import Subscription, to_bytes, to_text

HOST = "updates.push.services.mozilla.com"
_MOST_SECONDS = 24 * 3600
_CURVE = ec.SECP256R1()


@dataclass
class Device:
    """A browser: its keys, and what it could read of what reached it."""

    key: str  # the server's public key, which it subscribed with
    host: str = HOST
    private: ec.EllipticCurvePrivateKey = field(default_factory=lambda: ec.generate_private_key(_CURVE))
    auth: bytes = field(default_factory=lambda: uuid.uuid4().bytes)
    path: str = field(default_factory=lambda: f"/wpush/v2/{uuid.uuid4().hex}")
    messages: list[dict[str, Any]] = field(default_factory=list)

    @property
    def public(self) -> bytes:
        return self.private.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)

    @property
    def subscription(self) -> Subscription:
        endpoint = f"https://{self.host}{self.path}"
        return Subscription(endpoint=endpoint, p256dh=to_text(self.public), auth=to_text(self.auth), key=self.key)

    def decrypt(self, body: bytes) -> bytes:
        """As a browser does (RFC 8291). InvalidTag: it isn't for this device."""
        salt, length = body[:16], body[20]
        sender, sealed = body[21 : 21 + length], body[21 + length :]
        agreed = self.private.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(_CURVE, sender))
        secret = HKDF(SHA256(), 32, self.auth, b"WebPush: info\0" + self.public + sender).derive(agreed)
        key = HKDF(SHA256(), 16, salt, b"Content-Encoding: aes128gcm\0").derive(secret)
        nonce = HKDF(SHA256(), 12, salt, b"Content-Encoding: nonce\0").derive(secret)
        return AESGCM(key).decrypt(nonce, sealed, None).rstrip(b"\0").removesuffix(b"\x02")


class FakePush:
    """Called with each request, as a transport is. `answer`: what it says instead of taking the next ones."""

    def __init__(self) -> None:
        self.devices: dict[str, Device] = {}
        self.requests: list[httpx2.Request] = []
        self.answer: Callable[[], httpx2.Response] | None = None

    def subscribe(self, key: str, **given: Any) -> Device:  # noqa: ANN401
        device = Device(key, **given)
        self.devices[device.path] = device
        return device

    def forget(self, device: Device) -> None:
        del self.devices[device.path]

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self.answer is not None:
            return self.answer()
        if (device := self.devices.get(request.url.path)) is None or device.host != request.url.host:
            return httpx2.Response(HTTPStatus.GONE)
        if not _signed(request, device.key):
            return httpx2.Response(HTTPStatus.FORBIDDEN)
        if request.headers["Content-Encoding"] != "aes128gcm" or int(request.headers["TTL"]) <= 0:
            return httpx2.Response(HTTPStatus.BAD_REQUEST)
        device.messages.append(json.loads(device.decrypt(request.content)))
        return httpx2.Response(HTTPStatus.CREATED)


def _signed(request: httpx2.Request, key: str) -> bool:
    """By the key the device subscribed with, for this service, and not for more than a day (RFC 8292)."""
    scheme, _, rest = request.headers["Authorization"].partition(" ")
    given = dict(part.strip().split("=", 1) for part in rest.split(","))
    signed, _, signature = given["t"].rpartition(".")
    claims = json.loads(to_bytes(signed.partition(".")[2]))
    left = claims["exp"] - datetime.now(UTC).timestamp()
    raw = to_bytes(signature)
    whole = encode_dss_signature(int.from_bytes(raw[:32]), int.from_bytes(raw[32:]))
    try:
        public = ec.EllipticCurvePublicKey.from_encoded_point(_CURVE, to_bytes(key))
        public.verify(whole, signed.encode(), ec.ECDSA(SHA256()))
    except InvalidSignature:
        return False
    right = (scheme, given["k"], claims["aud"]) == ("vapid", key, f"https://{request.url.host}")
    return right and 0 < left <= _MOST_SECONDS and claims["sub"].startswith("https://")
