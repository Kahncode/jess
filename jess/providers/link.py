"""How an adapter reaches its provider: through what it is given, never by itself (`jess.commands.connections.broker`)."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol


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
