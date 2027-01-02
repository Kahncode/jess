"""
The road a model's requests take (tech §1.5, §4.7): paid for in the ledger, then through `secrets`, which adds the key.

It is under the model library, so no request of a model gets out another way: each is reserved from its own bytes
before it leaves, and settled once its answer ends, is cut or is left. Jess never has the key: what the library puts
in its place is dropped here, with every header but those the place needs.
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
    ModelCallError,
    ModelUnlistedError,
    OverLimitError,
    RequestRefusedError,
    VaultUnreachableError,
)
from jess.ai.metering import Meter, Price, bounds_of
from jess.ai.places import PLACES, ModelPlace
from jess.commands.costs.ledger import NOTHING, OverLimit, Purpose, reserve
from jess.commands.layer import CommandError
from jess.commands.models.picks import Pick
from jess.commands.models.prices import ModelNotListedError, price_of
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import NoAnswerError
from jess.commands.secrets.streaming import OpenedStream
from jess.db.database import Database
from jess.db.fencing import RunStoppedError
from shared.forward_contract import ForwardRequest
from shared.models_contract import Place

_SENT_HEADERS = ("accept", "content-type")
# Of an answer that is an error, what is read of it
_ERROR_BYTES = 64 * 1024


@dataclass(frozen=True)
class Caller:
    """
    Who calls which place, with its key, for what. `typed`: for a message you typed, which no limit stops (D99).

    `instead`: another model of the list should have answered, and couldn't.
    """

    user: UUID
    place: Place
    secret_id: UUID
    purpose: Purpose
    typed: bool = False
    instead: bool = False


class PaidTransport(httpx2.AsyncBaseTransport):
    def __init__(self, database: Database, secrets: SecretsClient, caller: Caller) -> None:
        self._database, self._secrets, self._caller = database, secrets, caller
        self._place = PLACES[caller.place]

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
            await bill.settle(NOTHING)
            raise await self._failure(opened)
        answer = _Paid(opened, meter, bill, self._place)
        return httpx2.Response(opened.head.status, headers=opened.head.headers, stream=answer)

    async def _failure(self, opened: OpenedStream) -> ModelCallError:
        body = b""
        try:
            async for chunk in opened.chunks():
                body += chunk
                if len(body) > _ERROR_BYTES:
                    break
        except NoAnswerError:
            pass  # its status says enough
        finally:
            await opened.aclose()
        headers = {name.lower(): value for name, value in opened.head.headers}
        return self._place.failure(opened.head.status, headers, _said(body) or {})

    async def _reserve(self, body: dict[str, Any], content: bytes) -> tuple[Bill, Meter]:
        """Pay for it at its most, before anything is sent. OverLimitError: a background call with no room."""
        caller = self._caller
        pick, paid = Pick(place=caller.place, model=str(body.get("model"))), self._place.about.paid
        async with self._database.transaction(user_id=caller.user) as session:
            try:
                row = await price_of(session, pick)
            except ModelNotListedError:
                raise ModelUnlistedError(self._place.about.label) from None
            bounds = bounds_of(Price.of(vars(row)), body, len(content))
            reserved = await reserve(
                session,
                caller.purpose,
                pick,
                bounds.worst if paid else None,
                typed=caller.typed,
                instead=caller.instead,
            )
        # Once the transaction is over, so the limit's card stays
        if isinstance(reserved, OverLimit):
            raise OverLimitError(reserved.limit)
        meter = Meter(bounds, self._place.reader, streamed=body.get("stream") is True)
        return Bill(self._database, caller.user, reserved.entry_id, free=not paid), meter

    async def _open(self, request: httpx2.Request, content: bytes) -> OpenedStream:
        caller, about = self._caller, self._place.about
        sent = (*_SENT_HEADERS, *about.passes)
        forwarded = ForwardRequest(
            user=caller.user,
            connection=caller.place.value,
            secret_id=caller.secret_id,
            method="POST",
            url=str(request.url),
            headers={name: request.headers[name] for name in sent if name in request.headers},
            # Encoded: the contract's type decodes it
            body=base64.b64encode(content),
            secret_header=about.header,
            secret_prefix=about.prefix,
        )
        return await self._secrets.stream(forwarded)


class _Paid(httpx2.AsyncByteStream):
    """The answer's body, metered as it passes. Closing it, whatever ended it, settles the call."""

    def __init__(self, opened: OpenedStream, meter: Meter, bill: Bill, place: ModelPlace) -> None:
        self._opened, self._meter, self._bill, self._place = opened, meter, bill, place

    @override
    async def __aiter__(self) -> AsyncIterator[bytes]:
        try:
            async for chunk in self._opened.chunks():
                self._meter.feed(chunk)
                for said in self._meter.parts:
                    if (broken := self._place.broken(said)) is not None:
                        raise broken
                yield chunk
        except NoAnswerError:
            raise AnswerCutError from None

    @override
    async def aclose(self) -> None:
        try:
            await self._opened.aclose()
        finally:
            await self._bill.settle(self._meter.used())


def _said(content: bytes) -> dict[str, Any] | None:
    try:
        said = json.loads(content)
    except ValueError:
        return None
    return said if isinstance(said, dict) else None


def _json(content: bytes) -> dict[str, Any]:
    if (body := _said(content)) is None:
        raise RequestRefusedError
    return body
