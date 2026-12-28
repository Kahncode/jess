"""
An answer passed on as it arrives, such as a model's (tech §1.5): the secret is masked even when two chunks share it.

What could be the start of the secret at the end of a chunk is held back until the next one tells, so a chunk that
holds none of it is never delayed.
"""

from collections.abc import AsyncIterator

import httpx2
from starlette.responses import StreamingResponse
from starlette.types import Receive, Scope, Send

from shared.core.logging import get_logger
from shared.stream_contract import STREAM_MEDIA_TYPE, StreamHead

MASK = "[secret]"


class CutError(Exception):
    """The service's answer stopped before its end, or is too long: raised so that the one to `jess` stops too."""


class Masker:
    def __init__(self, value: str | None) -> None:
        """`value`: None when no secret was sent, so there is none to mask."""
        self._value = (value or "").encode()
        self._held = b""

    def feed(self, chunk: bytes) -> bytes:
        """What can go out now."""
        if not self._value:
            return chunk
        text = (self._held + chunk).replace(self._value, MASK.encode())
        longest = min(len(self._value) - 1, len(text))
        held = next((size for size in range(longest, 0, -1) if text.endswith(self._value[:size])), 0)
        self._held = text[len(text) - held :]
        return text[: len(text) - held]

    def rest(self) -> bytes:
        """What was held back, once nothing follows."""
        held, self._held = self._held, b""
        return held


class StreamedAnswer(StreamingResponse):
    """The service's answer, whatever its status: its head, then its body, masked. It always closes the request."""

    def __init__(
        self, answer: httpx2.Response, head: StreamHead, value: str | None, *, connection: str, limit: int
    ) -> None:
        self._answer, self._masker = answer, Masker(value)
        self._connection, self._limit = connection, limit
        super().__init__(self._parts(head), media_type=STREAM_MEDIA_TYPE)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await self._answer.aclose()

    async def _parts(self, head: StreamHead) -> AsyncIterator[bytes]:
        yield head.model_dump_json().encode() + b"\n"
        size = 0
        try:
            async for chunk in self._answer.aiter_bytes():
                size += len(chunk)
                if size > self._limit:
                    raise CutError
                if ready := self._masker.feed(chunk):
                    yield ready
        except httpx2.HTTPError as error:
            # The error's name only: its words may quote the secret
            get_logger().warning("An answer was cut", connection=self._connection, error=type(error).__name__)
            raise CutError from None
        if rest := self._masker.rest():
            yield rest
