"""One request of a sign-in, to an address that may be one a server gave: HTTPS, on the web, never redirected, and short."""

import json
from typing import Any

import httpx2

from jess_secrets.broker import address_of
from jess_secrets.errors import NoAnswerError, RefusedAddressError
from jess_secrets.mcp.servers import is_public
from shared.core.logging import get_logger

_TIMEOUT_SECONDS = 20
_MAX_BYTES = 256 * 1024


def public_address(text: str) -> tuple[httpx2.URL, str]:
    """The address, and its host as an allowed one is written. Refused when it isn't HTTPS on the web."""
    url, host = address_of(text)
    if not is_public(host):
        raise RefusedAddressError
    return url, host


async def ask(
    http: httpx2.AsyncClient,
    method: str,
    address: str,
    **given: Any,  # noqa: ANN401 - httpx2's own
) -> tuple[httpx2.Response, dict[str, Any] | None]:
    """The answer, and its JSON object if it is one. `NoAnswerError` when there is none."""
    url, _ = public_address(address)
    try:
        async with http.stream(method, url, timeout=_TIMEOUT_SECONDS, **given) as response:
            body = b"" if _is_stream(response) else await _short(response)
    except httpx2.HTTPError as error:
        # The error's name only: its words may quote the request
        get_logger().warning("No answer to a server's sign-in", error=type(error).__name__)
        raise NoAnswerError from None
    return response, _object(body)


def _is_stream(response: httpx2.Response) -> bool:
    return response.headers.get("content-type", "").lower().startswith("text/event-stream")


async def _short(response: httpx2.Response) -> bytes:
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body += chunk
        if len(body) > _MAX_BYTES:
            raise NoAnswerError
    return bytes(body)


def _object(body: bytes) -> dict[str, Any] | None:
    try:
        found = json.loads(body)
    except ValueError, RecursionError:
        return None
    return found if isinstance(found, dict) else None
