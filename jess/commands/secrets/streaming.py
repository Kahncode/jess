"""An answer that `secrets` passes on as it arrives (`shared.stream_contract`), such as a model's reply."""

from collections.abc import AsyncIterator
from http import HTTPStatus

import httpx2
from pydantic import ValidationError

from jess.commands.secrets.refusals import NoAnswerError, SecretsLostError, refusal
from shared.stream_contract import MAX_HEAD_BYTES, StreamHead


class OpenedStream:
    """The service's status and headers, then its body. NoAnswerError from `chunks`: it was cut."""

    def __init__(self, response: httpx2.Response, head: StreamHead, first: bytes, rest: AsyncIterator[bytes]) -> None:
        self.head = head
        self._response, self._first, self._rest = response, first, rest

    async def chunks(self) -> AsyncIterator[bytes]:
        if self._first:
            yield self._first
        try:
            async for chunk in self._rest:
                yield chunk
        except httpx2.HTTPError:
            raise NoAnswerError from None

    async def aclose(self) -> None:
        await self._response.aclose()


async def opened(response: httpx2.Response) -> OpenedStream:
    """Read the head of an answer just opened. What `secrets` refused is raised, as for any other call."""
    try:
        return await _with_head(response)
    except BaseException:
        await response.aclose()
        raise


async def _with_head(response: httpx2.Response) -> OpenedStream:
    if not response.is_success:
        await response.aread()
        if response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR:
            raise SecretsLostError  # it failed at an unknown point, maybe after sending
        raise refusal(response)
    chunks, read = response.aiter_raw(), b""
    async for chunk in chunks:
        read += chunk
        line, end, first = read.partition(b"\n")
        if end:
            return OpenedStream(response, _head(line), first, chunks)
        if len(read) > MAX_HEAD_BYTES:
            break
    raise SecretsLostError


def _head(line: bytes) -> StreamHead:
    try:
        return StreamHead.model_validate_json(line)
    except ValidationError:
        raise SecretsLostError from None
