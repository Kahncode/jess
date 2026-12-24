"""The interface for how long a trip takes (tech §3.7), from one position to another."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Protocol

from jess.providers.places import Position


class RouteMode(StrEnum):
    BIKE = "bike"
    TRANSIT = "transit"
    DRIVING = "driving"
    WALKING = "walking"


@dataclass(frozen=True)
class Moment:
    """When you leave, or when you must be there."""

    at: datetime
    arriving: bool = False


@dataclass(frozen=True)
class Journey:
    origin: Position
    destination: Position
    when: Moment


class NoTimetableError(Exception):
    """Public transport isn't known for that day: it is too far ahead, or too long ago."""


class RoutesProvider(Protocol):
    async def duration(self, journey: Journey, mode: RouteMode, now: datetime) -> timedelta | None:
        """
        How long it takes, None when there is no way to go so.

        By public transport, waiting is part of it: from the moment you leave until you are there, or from leaving until
        the moment you must be there. Driving counts the traffic usual at that moment, whichever it is.

        Raises `NoTimetableError`, or a `ProviderError`. `ClientRefusedError`: the key no longer works, or not for this.
        """
        ...
