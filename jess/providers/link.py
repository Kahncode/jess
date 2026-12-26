"""How an adapter reaches its provider: through what it is given, never by itself (`jess.commands.connections.broker`)."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal, Protocol


@dataclass(frozen=True)
class Answer:
    status: int
    body: bytes
    # Seconds to wait before asking again, when the provider says
    retry_after: int | None = None


class Link(Protocol):
    async def get(self, address: str, parameters: Mapping[str, str]) -> Answer:
        """The provider's answer, whatever its status. Raises a `ProviderError` when there is none."""
        ...

    async def send(
        self,
        method: Literal["POST", "PUT", "PATCH", "DELETE"],
        address: str,
        parameters: Mapping[str, str],
        body: Mapping[str, Any] | None,
        *,
        etag: str | None = None,
    ) -> Answer:
        """
        A write, of this version of what is there when `etag` names one. The provider's answer, whatever its status.

        Raises `WriteRefusedError` when the broker doesn't let it out, and a `ProviderError` when there is no answer: it
        may then have been written.
        """
        ...
