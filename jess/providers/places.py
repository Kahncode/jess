"""
The interface for looking places up (tech §5.1): suggestions as you type, then a place by its ID.

The suggestions and the one you pick belong to one session, which the provider bills once: a new one for each place chosen. Every name and address is
someone else's words, to show as text (tech §1.3).
"""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True)
class Position:
    latitude: float
    longitude: float


@dataclass(frozen=True)
class Suggestion:
    # At its provider
    external_id: str
    name: str
    # Its short form: the street and the town
    address: str
    # What it is, "Car repair"; None for a plain address
    kind: str | None
    # From where you asked near to
    meters: int | None


@dataclass(frozen=True)
class FoundPlace:
    """Either may be empty, never both."""

    name: str
    address: str


class PlacesProvider(Protocol):
    """
    Raises a `ProviderError`.

    `ClientRefusedError`: the key no longer works, or not for this; its setup's test says why. `NotSignedInError`:
    there is no key.
    """

    async def suggest(
        self, typed: str, session: UUID, *, near: Position | None = None, language: str | None = None
    ) -> tuple[Suggestion, ...]:
        """The best first. `near`: what is around it comes before the rest, with how far it is."""
        ...

    async def find(
        self, external_id: str, session: UUID | None = None, *, language: str | None = None
    ) -> FoundPlace | None:
        """Its name and address now, None when the provider no longer knows it. It ends the session, if there is one."""
        ...

    async def locate(self, external_id: str, session: UUID | None = None) -> Position | None:
        """Its position alone, as `find`."""
        ...
