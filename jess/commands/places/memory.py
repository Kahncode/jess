"""
What Google Maps said of a place, kept for a few minutes so that one screen or one replan doesn't ask twice (D103).

In memory alone: Google's terms let a place's ID be stored, and neither its name nor its address. Never write an answer
to the database, a log or the calendar, nor lengthen `KEPT` to save requests.
"""

import asyncio
import uuid
from collections.abc import Awaitable, Callable, Hashable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID
from weakref import WeakValueDictionary

from jess.providers.places import FoundPlace, PlacesProvider, Position

KEPT = timedelta(minutes=10)


@dataclass(frozen=True)
class _Answer[V]:
    value: V
    at: datetime


class Kept[K: Hashable, V]:
    """Answers, each asked for once within `KEPT`, also by those that ask at the same time."""

    def __init__(self) -> None:
        self._answers: dict[K, _Answer[V]] = {}
        self._asking: WeakValueDictionary[K, asyncio.Lock] = WeakValueDictionary()

    async def get(self, key: K, now: datetime, ask: Callable[[], Awaitable[V]]) -> V:
        """What `ask` raises isn't kept: it is asked again next time."""
        lock = self._asking.setdefault(key, asyncio.Lock())
        async with lock:
            self._answers = {each: answer for each, answer in self._answers.items() if now - answer.at < KEPT}
            if (known := self._answers.get(key)) is None:
                known = self._answers[key] = _Answer(await ask(), now)
            return known.value


class PlaceMemory:
    """One for each process, or for each piece of work. What Google Maps doesn't know is remembered too, as None."""

    def __init__(self) -> None:
        self._at_address = Kept[tuple[str, Position | None], Position | None]()
        self._at_id = Kept[str, Position | None]()
        self._shown = Kept[tuple[str, str | None], FoundPlace | None]()

    async def at_address(
        self, places: PlacesProvider, address: str, now: datetime, near: Position | None = None
    ) -> Position | None:
        """Where an address is. Raises a `ProviderError`, as all of these."""

        async def ask() -> Position | None:
            lookup = uuid.uuid4()
            first = next(iter(await places.suggest(address, lookup, near=near)), None)
            return await places.locate(first.external_id, lookup) if first else None

        return await self._at_address.get((address, near), now, ask)

    async def at_id(self, places: PlacesProvider, ref: str, now: datetime) -> Position | None:
        """Where a place of Google Maps is. Never by its words: a search could find another place."""
        return await self._at_id.get(ref, now, lambda: places.locate(ref))

    async def shown(
        self, places: PlacesProvider, ref: str, language: str | None, now: datetime, lookup: UUID | None = None
    ) -> FoundPlace | None:
        """Its name and address now. `lookup`: the one it was found by, which this ends."""
        return await self._shown.get((ref, language), now, lambda: places.find(ref, lookup, language=language))
