"""
What `jess` and the `secrets` container say to each other about notifications (tech §3.12), typed once for both.

A device subscribes with its browser's push service: an address there, and the keys its notifications are encrypted
with. `secrets` alone holds the key that signs them, whose public half is `Subscription.key`.
"""

import base64
import binascii
import re
from enum import StrEnum
from typing import Annotated
from uuid import UUID

import httpx2
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import AfterValidator, AwareDatetime, StringConstraints

from shared.secrets_contract import Data

# The browsers' push services: Chrome, Brave, Opera and Edge on a phone, Firefox, then Safari
PUSH_HOSTS = frozenset({"fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com"})
# Edge on Windows: one of its hosts, whose name is directly under this one
WINDOWS_HOSTS = "notify.windows.com"
_WINDOWS_HOST = re.compile(rf"[a-z0-9-]+\.{re.escape(WINDOWS_HOSTS)}")
_HTTPS_PORT = 443
# What fits in the one record of 4096 bytes every push service takes (RFC 8291 §4)
MAX_PAYLOAD_BYTES = 3993
_AUTH_BYTES = 16


def push_address(text: str) -> httpx2.URL | None:
    """The address as it will be called, None unless it is HTTPS on the host of a browser's push service."""
    try:
        url = httpx2.URL(text)
    except httpx2.InvalidURL, ValueError:
        return None
    if url.scheme != "https" or url.userinfo or url.port not in (None, _HTTPS_PORT):
        return None
    return url if url.host in PUSH_HOSTS or _WINDOWS_HOST.fullmatch(url.host) else None


def to_text(content: bytes) -> str:
    """As Web Push writes bytes: base64url without padding."""
    return base64.urlsafe_b64encode(content).rstrip(b"=").decode()


def to_bytes(text: str) -> bytes:
    try:
        content = base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)
    except binascii.Error:
        content = b""
    if to_text(content) != text or not text:
        msg = "Not base64url without padding"
        raise ValueError(msg)
    return content


def _public_key(text: str) -> str:
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), to_bytes(text))
    return text


def _auth(text: str) -> str:
    if len(to_bytes(text)) != _AUTH_BYTES:
        msg = "Not a secret of 16 bytes"
        raise ValueError(msg)
    return text


def _fits(text: str) -> str:
    if len(text.encode()) > MAX_PAYLOAD_BYTES:
        msg = "Too long for one notification"
        raise ValueError(msg)
    return text


# An uncompressed point of P-256
PublicKey = Annotated[str, StringConstraints(min_length=87, max_length=87), AfterValidator(_public_key)]


class Subscription(Data):
    """What a browser's `PushSubscription` says, with the key it was made for."""

    endpoint: Annotated[str, StringConstraints(pattern=r"^[\x21-\x7e]{1,2000}$")]
    p256dh: PublicKey
    auth: Annotated[str, StringConstraints(max_length=30), AfterValidator(_auth)]
    key: PublicKey


class PushKey(Data):
    """The public half of the key that signs the notifications: a browser subscribes with it."""

    key: PublicKey


class SendPush(Data):
    user: UUID
    subscription: Subscription
    payload: Annotated[str, AfterValidator(_fits)]
    # When it no longer matters: never sent after, and the push service drops it then
    until: AwareDatetime


class PushResult(StrEnum):
    SENT = "sent"
    # The push service no longer knows this device, or the device subscribed with another key: nothing will reach it
    GONE = "gone"
    # It didn't answer, or not now: worth another try
    LATER = "later"
    # It won't take this one
    REFUSED = "refused"
    # Out of date, so not sent
    LATE = "late"


class PushSent(Data):
    result: PushResult
