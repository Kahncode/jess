"""Headers, query parameters and small JSON bodies for the request log, with secrets masked."""

import json
import re
from typing import Any

from starlette.datastructures import Headers

# Bodies larger than this are not logged (they are always streamed through untouched)
MAX_LOGGED_BODY_BYTES = 8 * 1024

MASK = "***"
# Searched in the lowercase name without separators, so `access_token`, `accessToken` and `X-Access-Token` all match
_SECRET_PARTS = (
    "apikey",
    "authorization",
    # The recovery kit's last line (tech §2.8)
    "checkcode",
    "cookie",
    "credential",
    "jwt",
    "passphrase",
    "passwd",
    "password",
    "privatekey",
    "pwd",
    "secret",
    # The setup code that creates a passkey (tech §1.9)
    "setupcode",
    "signature",
    "token",
)


# The whole name: the one-time code a provider's sign-in sends the browser back with (tech §5.1)
_SECRET_NAMES = frozenset({"code"})


def is_secret_key(key: str) -> bool:
    """Tell whether a JSON key, header name or query parameter looks like it holds a secret."""
    compact = re.sub(r"[^a-z0-9]", "", key.lower())
    return compact in _SECRET_NAMES or any(part in compact for part in _SECRET_PARTS)


def _mask_item(key: str, value: Any) -> Any:  # noqa: ANN401
    if not is_secret_key(key):
        return mask_secrets(value)
    # Counts such as `input_tokens: 5` are not secrets
    is_count = "tokens" in key.lower() and isinstance(value, int | float)
    return value if is_count else MASK


def mask_secrets(value: Any) -> Any:  # noqa: ANN401
    """Return a copy of parsed JSON with the value of every secret-looking key replaced by `***`."""
    if isinstance(value, list):
        return [mask_secrets(item) for item in value]
    if not isinstance(value, dict):
        return value
    masked = {key: _mask_item(str(key), item) for key, item in value.items()}
    # A validation error (422) repeats the rejected value: {"loc": ["body", "password"], "input": "hunter2"}
    loc = value.get("loc")
    if isinstance(loc, list) and any(is_secret_key(str(part)) for part in loc):
        masked |= {key: MASK for key in ("input", "ctx") if key in value}
    return masked


class BodyCapture:
    """Collects the chunks of a body as they pass. `value()` is the masked JSON, None if empty, too large or not JSON."""

    def __init__(self, headers: Headers) -> None:
        self.size = 0
        self._chunks: list[bytes] = []
        content_type = headers.get("content-type", "").split(";")[0].strip().lower()
        self._enabled = content_type == "application/json" or content_type.endswith("+json")

    def add(self, chunk: bytes) -> None:
        self.size += len(chunk)
        if self.size > MAX_LOGGED_BODY_BYTES:
            self._enabled = False
            self._chunks.clear()
        elif self._enabled:
            self._chunks.append(chunk)

    def value(self) -> Any:  # noqa: ANN401
        if not self._enabled or not self._chunks:
            return None
        try:
            return mask_secrets(json.loads(b"".join(self._chunks)))
        except ValueError, RecursionError:  # Invalid or too deeply nested
            return None
