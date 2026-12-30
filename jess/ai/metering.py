"""
What a request may cost at most, before it is sent, and what its answer says it did (tech §4.7).

A token is at least one byte of the request, so its size bounds what is read, and so does the model's context. What is
written is bounded by the request's own limit, or the model's. The provider says the real cost at the end of its
answer. When it can't, as when the answer is cut, the cost is worked out from what was sent and what arrived. An answer
that wasn't streamed is written before it is sent: without the whole of it, it counts as the longest there could be.
A search of the web that goes with the request has its own fee, and what it finds is read too.
"""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from jess.commands.costs.ledger import Used

# A token is about four bytes of English, less in other languages and in code
_BYTES_A_TOKEN = 3
_LIMITS = ("max_tokens", "max_completion_tokens")
_WRITTEN = ("content", "reasoning", "arguments")

# OpenRouter's search of the web: always one, before the model reads. The engine, its mode and the number of results
# are all fixed, as they make the fee
WEB_SEARCH = {"id": "web", "engine": "exa", "mode": "auto", "max_results": 5, "search_prompt": "Found on the web:"}
_SEARCH_FEE = Decimal("0.007")
# Of all its results: excerpts have no fixed limit, but are of 4,000 characters at most as a rule. Twice that for each
_FOUND_TOKENS = 5 * 8_000


@dataclass(frozen=True)
class Price:
    """In dollars: a token read, one written, a call; with the model's own bounds."""

    read: Decimal
    written: Decimal
    call: Decimal
    context_tokens: int
    max_written_tokens: int


@dataclass(frozen=True)
class Bounds:
    price: Price
    size: int
    most_written: int
    # Read beside the request, and paid beside the tokens: a search of the web
    found_tokens: int = 0
    fee: Decimal = Decimal(0)

    @property
    def worst(self) -> Decimal:
        return self.of(self.read(self.size), self.most_written)

    def read(self, sent: int) -> int:
        """The tokens read when that many were sent: with what a search found, no more than the context."""
        return min(sent + self.found_tokens, self.price.context_tokens)

    def of(self, read: int, written: int) -> Decimal:
        return self.price.read * read + self.price.written * written + self.price.call + self.fee


def bounds_of(price: Price, body: dict[str, Any], size: int) -> Bounds:
    asked = [body[name] for name in _LIMITS if isinstance(body.get(name), int) and body[name] > 0]
    most_written = min([*asked, price.max_written_tokens])
    if WEB_SEARCH in (body.get("plugins") or []):
        return Bounds(price, size, most_written, _FOUND_TOKENS, _SEARCH_FEE)
    return Bounds(price, size, most_written)


class Meter:
    """Reads an answer as it passes, streamed as events or whole, for what it used."""

    def __init__(self, bounds: Bounds, *, streamed: bool) -> None:
        self._bounds, self._streamed = bounds, streamed
        self._left, self._written_bytes = b"", 0
        self._usage: dict[str, Any] | None = None
        # A streamed answer is read as it passes; one that isn't, whole or not at all
        self._readable = streamed

    def feed(self, chunk: bytes) -> None:
        self._left += chunk
        if self._streamed:
            *lines, self._left = self._left.split(b"\n")
            for line in lines:
                if line.startswith(b"data:"):
                    self._read(line.removeprefix(b"data:"))

    def used(self) -> Used:
        """What the call used, from all that arrived."""
        if self._left and not self._streamed:
            self._readable = self._read(self._left)
            self._left = b""
        if self._usage is not None and (cost := cost_of(self._usage)) is not None:
            read, written = _count(self._usage.get("prompt_tokens")), _count(self._usage.get("completion_tokens"))
            return Used(cost, read, written)
        if not self._readable or self._bounds.fee:
            # What a search found, which was read, can't be told from the answer
            return self.unknown()
        return self._estimate(min(-(-self._written_bytes // _BYTES_A_TOKEN), self._bounds.most_written))

    def unknown(self) -> Used:
        """What a call used that was sent, with nothing to say how much was written: the most it could."""
        return self._estimate(self._bounds.most_written)

    def _estimate(self, written: int) -> Used:
        read = self._bounds.read(self._bounds.size // _BYTES_A_TOKEN + 1)
        return Used(self._bounds.of(read, written), read, written, estimated=True)

    def _read(self, data: bytes) -> bool:
        """Whether it could be read."""
        try:
            said = json.loads(data)
        except ValueError:
            return False  # the end mark, or a whole answer cut in the middle
        if not isinstance(said, dict):
            return False
        if isinstance(usage := said.get("usage"), dict):
            self._usage = usage
        self._written_bytes += sum(len(text.encode(errors="replace")) for text in _written(said.get("choices")))
        return True


def _written(said: Any) -> Iterator[str]:  # noqa: ANN401 - any JSON
    """What the model wrote, wherever it is in the answer: its text, its thinking and its tools' arguments."""
    if isinstance(said, list):
        for each in said:
            yield from _written(each)
    elif isinstance(said, dict):
        for name, value in said.items():
            if name in _WRITTEN and isinstance(value, str):
                yield value
            elif isinstance(value, dict) or name == "tool_calls":
                yield from _written(value)


def cost_of(usage: dict[str, Any]) -> Decimal | None:
    """In dollars: OpenRouter's charge, and the provider's own when your key there paid it."""
    if (cost := _dollars(usage.get("cost"))) is None:
        return None
    details = usage.get("cost_details")
    if usage.get("is_byok") and isinstance(details, dict):
        cost += _dollars(details.get("upstream_inference_cost")) or Decimal(0)
    return cost


def _dollars(value: Any) -> Decimal | None:  # noqa: ANN401 - any JSON
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    return amount if amount.is_finite() and 0 <= amount < 1_000_000 else None  # noqa: PLR2004 - the column's


def _count(value: Any) -> int | None:  # noqa: ANN401 - any JSON
    return value if isinstance(value, int) and 0 <= value < 2**31 else None
