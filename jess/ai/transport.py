"""
The road a model's requests take (tech §1.5, §4.7): paid for in the ledger, then through `secrets`, which adds the key.

It is under the model library, so no request of a model gets out another way: each is reserved from its own bytes
before it leaves, and settled once its answer ends, is cut or is left. Jess never has the key: what the library puts
in its place is dropped here, with every header but two.
"""

import base64
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any, override
from uuid import UUID

import httpx2

from jess.ai.billing import FAILED, NOT_SENT, Bill
from jess.ai.failures import (
    AnswerCutError,
    ModelGoneError,
    OverLimitError,
    RequestRefusedError,
    VaultUnreachableError,
    of_status,
)
from jess.ai.metering import Meter, Price, bounds_of
from jess.commands.costs.ledger import NOTHING, OverLimit, Purpose, reserve
from jess.commands.layer import CommandError
from jess.commands.models.prices import ModelNotListedError, price_of
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import NoAnswerError
from jess.commands.secrets.streaming import OpenedStream
from jess.db.database import Database
from jess.db.fencing import RunStoppedError
from shared.forward_contract import ForwardRequest
from shared.models_contract import MODELS_CONNECTION

_SENT_HEADERS = ("accept", "content-type")


@dataclass(frozen=True)
class Caller:
    """Who calls, with which key, for what. `typed`: for a message you typed, which no limit stops (D99)."""

    user: UUID
    secret_id: UUID
    purpose: Purpose
    typed: bool = False


class PaidTransport(httpx2.AsyncBaseTransport):
    def __init__(self, database: Database, secrets: SecretsClient, caller: Caller) -> None:
        self._database, self._secrets, self._caller = database, secrets, caller

    @override
    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        content = await request.aread()
        body = _json(content)
        bill, meter = await self._reserve(body, content)
        try:
            opened = await self._open(request, content)
        except CommandError as error:
            await bill.settle(NOTHING if type(error) in NOT_SENT else meter.unknown())
            raise FAILED.get(type(error), VaultUnreachableError) from None
        except RunStoppedError:
            # `secrets` refused it, so nothing left
            await bill.settle(NOTHING)
            raise
        except BaseException:
            # Stopped before the first word: what was sent may be billed
            await bill.settle(meter.used())
            raise
        if opened.head.status >= HTTPStatus.BAD_REQUEST:
            await opened.aclose()
            await bill.settle(NOTHING)
            raise of_status(opened.head.status)
        return httpx2.Response(opened.head.status, headers=opened.head.headers, stream=_Paid(opened, meter, bill))

    async def _reserve(self, body: dict[str, Any], content: bytes) -> tuple[Bill, Meter]:
        """Pay for it at its most, before anything is sent. OverLimitError: a background call with no room."""
        model, caller = str(body.get("model")), self._caller
        async with self._database.transaction(user_id=caller.user) as session:
            try:
                row = await price_of(session, model)
            except ModelNotListedError:
                raise ModelGoneError from None
            price = Price(row.read_price, row.written_price, row.call_price, row.context_tokens, row.max_written_tokens)
            bounds = bounds_of(price, body, len(content))
            reserved = await reserve(session, caller.purpose, model, bounds.worst, typed=caller.typed)
        # Once the transaction is over, so the limit's card stays
        if isinstance(reserved, OverLimit):
            raise OverLimitError(reserved.limit)
        meter = Meter(bounds, streamed=body.get("stream") is True)
        return Bill(self._database, caller.user, reserved.entry_id), meter

    async def _open(self, request: httpx2.Request, content: bytes) -> OpenedStream:
        caller = self._caller
        forwarded = ForwardRequest(
            user=caller.user,
            connection=MODELS_CONNECTION,
            secret_id=caller.secret_id,
            method="POST",
            url=str(request.url),
            headers={name: request.headers[name] for name in _SENT_HEADERS if name in request.headers},
            # Encoded: the contract's type decodes it
            body=base64.b64encode(content),
        )
        return await self._secrets.stream(forwarded)


class _Paid(httpx2.AsyncByteStream):
    """The answer's body, metered as it passes. Closing it, whatever ended it, settles the call."""

    def __init__(self, opened: OpenedStream, meter: Meter, bill: Bill) -> None:
        self._opened, self._meter, self._bill = opened, meter, bill

    @override
    async def __aiter__(self) -> AsyncIterator[bytes]:
        try:
            async for chunk in self._opened.chunks():
                self._meter.feed(chunk)
                yield chunk
        except NoAnswerError:
            raise AnswerCutError from None

    @override
    async def aclose(self) -> None:
        try:
            await self._opened.aclose()
        finally:
            await self._bill.settle(self._meter.used())


def _json(content: bytes) -> dict[str, Any]:
    try:
        body = json.loads(content)
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise RequestRefusedError
    return body
