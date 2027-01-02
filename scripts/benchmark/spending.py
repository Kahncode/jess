"""
What a benchmark spends: each request is sent only if the most it could cost still fits under the limit.

The sums are Jess's own (`jess.ai.metering`). `Paid` takes the place of `jess.ai.transport`, without a database or
`secrets`: it sends the key itself.
"""

import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass, field
from decimal import Decimal
from http import HTTPStatus
from typing import override

import httpx2
from pydantic_ai.models import Model

from jess.ai.client import model_over
from jess.ai.failures import AnswerCutError, ModelCallError, ModelDownError, ModelKeyRefusedError, of_status
from jess.ai.metering import ByCharge, Meter, Price, bounds_of
from jess.commands.costs.ledger import Used
from jess.commands.models.picks import Pick
from jess.commands.models.places import ABOUT
from jess.commands.models.prices import Listed, entries_of, row_of
from shared.models_contract import Place

# A token is about this many bytes of what is sent
_BYTES_A_TOKEN = 3
_ABOUT = ABOUT[Place.OPENROUTER]


class LimitReachedError(ModelCallError):
    code = "limit_reached"

    def __init__(self) -> None:
        super().__init__("The next request could go over the limit")


class _WeighedError(ModelCallError):
    """The request was read, and not sent."""


@dataclass
class Spending:
    limit: Decimal
    spent: Decimal = field(default=Decimal(0), init=False)

    def make_room(self, most: Decimal) -> None:
        if self.spent + most > self.limit:
            raise LimitReachedError


class Paid(httpx2.AsyncBaseTransport):
    def __init__(self, outside: httpx2.AsyncBaseTransport, key: str, price: Price, spending: Spending) -> None:
        self._outside, self._key, self._price, self._spending = outside, key, price, spending

    @override
    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        content = await request.aread()
        body = json.loads(content)
        bounds = bounds_of(self._price, body, len(content))
        self._spending.make_room(bounds.worst)
        meter = Meter(bounds, ByCharge(), streamed=body.get("stream") is True)
        request.headers["authorization"] = f"Bearer {self._key}"
        # The meter reads the answer as it arrives, before anything decodes it
        request.headers["accept-encoding"] = "identity"
        try:
            answer = await self._outside.handle_async_request(request)
        except httpx2.ConnectError:
            raise ModelDownError from None
        except httpx2.HTTPError:
            # It may have got the request
            self.pay(meter.unknown())
            raise ModelDownError from None
        except BaseException:
            self.pay(meter.used())
            raise
        if answer.status_code >= HTTPStatus.BAD_REQUEST:
            await answer.aclose()
            raise of_status(answer.status_code, _ABOUT.label)
        assert isinstance(answer.stream, httpx2.AsyncByteStream)  # noqa: S101 - of an async transport
        encoded = answer.headers.get("content-encoding", "identity").lower() != "identity"
        stream = _Metered(answer.stream, meter, self, encoded=encoded)
        return httpx2.Response(answer.status_code, headers=answer.headers, stream=stream)

    def pay(self, used: Used) -> None:
        self._spending.spent += used.cost


class _Metered(httpx2.AsyncByteStream):
    """The answer, metered as it passes and paid once closed, whatever ended it. Encoded, it counts as the longest."""

    def __init__(self, answer: httpx2.AsyncByteStream, meter: Meter, paid: Paid, *, encoded: bool) -> None:
        self._answer, self._meter, self._paid, self._encoded = answer, meter, paid, encoded
        self._closed = False

    @override
    async def __aiter__(self) -> AsyncIterator[bytes]:
        try:
            async for chunk in self._answer:
                self._meter.feed(chunk)
                yield chunk
        except httpx2.HTTPError:
            raise AnswerCutError from None

    @override
    async def aclose(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            await self._answer.aclose()
        finally:
            self._paid.pay(self._meter.unknown() if self._encoded else self._meter.used())


class _Scale(httpx2.AsyncBaseTransport):
    """Reads how big a request is, and sends nothing."""

    def __init__(self) -> None:
        self.size = 0

    @override
    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        self.size += len(await request.aread())
        raise _WeighedError


@dataclass(frozen=True)
class Offered:
    """A model OpenRouter offers, and its price."""

    name: str
    price: Price

    def model(self, outside: httpx2.AsyncBaseTransport, key: str, spending: Spending) -> Model:
        return model_over(Paid(outside, key, self.price, spending), _pick(self.name))


async def weigh(run: Callable[[Model], Awaitable[object]], name: str) -> int:
    """About how many tokens it sends, with nothing sent."""
    scale = _Scale()
    with suppress(_WeighedError):
        await run(model_over(scale, _pick(name)))
    return scale.size // _BYTES_A_TOKEN


async def offered(outside: httpx2.AsyncBaseTransport, key: str) -> dict[str, Offered]:
    """Every model with a known price, by name. Reading them costs nothing."""
    headers = {"authorization": f"Bearer {key}"}
    # Not closed: it would close `outside` with it
    client = httpx2.AsyncClient(transport=outside, headers=headers, trust_env=False)
    try:
        answer = await client.get(f"{_ABOUT.api}/models")
    except httpx2.HTTPError:
        raise ModelDownError from None
    if answer.status_code == HTTPStatus.UNAUTHORIZED:
        raise ModelKeyRefusedError(_ABOUT.label)
    if answer.status_code != HTTPStatus.OK:
        raise of_status(answer.status_code, _ABOUT.label)
    return {each.id: Offered(each.id, _price(each)) for each in entries_of(answer.json()["data"])}


def _price(entry: Listed) -> Price:
    return Price.of(row_of(entry))


def _pick(name: str) -> Pick:
    return Pick(place=Place.OPENROUTER, model=name)
