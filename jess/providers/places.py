"""
The interface for looking places up (tech §5.1): suggestions as you type, then the one you pick.

Both belong to one session, which the provider bills once: a new one for each place chosen. Every name and address is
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
    address: str
    position: Position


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

    async def find(self, external_id: str, session: UUID, *, language: str | None = None) -> FoundPlace:
        """The address and position of a suggestion. It ends the session."""
        ...

    async def locate(self, external_id: str, session: UUID) -> Position:
        """Its position alone. It ends the session."""
        ...
