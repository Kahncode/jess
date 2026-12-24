"""
The travel times Google Maps gave, so the same trip asked twice within a few minutes is one request (tech §3.7, D89).

In memory alone, and for minutes: Google's terms let positions be kept for 30 days, and no travel time at all. Never
write one to the database, nor lengthen `KEPT` to save requests.
"""

import asyncio
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from weakref import WeakValueDictionary

from jess.providers.routes import Journey, Moment, RouteMode, RoutesProvider

KEPT = timedelta(minutes=10)
type _Trip = tuple[Journey, RouteMode]


@dataclass(frozen=True)
class _Answer:
    # None: there is no way to go so
    lasts: timedelta | None
    at: datetime


class RouteMemory:
    """One for each process, or for each piece of work: what holds it decides how far it is shared."""

    def __init__(self) -> None:
        self._answers: dict[_Trip, _Answer] = {}
        self._asking: WeakValueDictionary[_Trip, asyncio.Lock] = WeakValueDictionary()

    async def duration(
        self, provider: RoutesProvider, journey: Journey, mode: RouteMode, now: datetime
    ) -> timedelta | None:
        """As `RoutesProvider.duration`. What it raises isn't kept: it is asked again next time."""
        trip = _same_for(journey, mode), mode
        lock = self._asking.setdefault(trip, asyncio.Lock())
        async with lock:
            self._forget(now)
            if trip not in self._answers:
                self._answers[trip] = _Answer(await provider.duration(trip[0], mode, now), now)
            return self._answers[trip].lasts

    def _forget(self, now: datetime) -> None:
        self._answers = {trip: answer for trip, answer in self._answers.items() if now - answer.at < KEPT}


def _same_for(journey: Journey, mode: RouteMode) -> Journey:
    """Without what changes nothing for this mode: by bike and on foot, no time of day does."""
    match mode:
        case RouteMode.BIKE | RouteMode.WALKING:
            when = Moment(datetime.min)  # noqa: DTZ901 - no time at all, never sent
        case RouteMode.DRIVING:
            when = Moment(journey.when.at)
        case RouteMode.TRANSIT:
            when = journey.when
    return replace(journey, when=when)
