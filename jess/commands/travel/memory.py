"""
The travel times Google Maps gave, so the same trip asked twice within a few minutes is one request (tech §3.7, D89).

In memory alone, and for minutes: Google's terms let no travel time be kept at all. Never write one to the database, nor
keep one longer to save requests.
"""

from dataclasses import replace
from datetime import datetime, timedelta

from jess.commands.places.memory import Kept
from jess.providers.routes import Journey, Moment, RouteMode, RoutesProvider


class RouteMemory:
    """One for each process, or for each piece of work: what holds it decides how far it is shared."""

    def __init__(self) -> None:
        # None: there is no way to go so
        self._answers = Kept[tuple[Journey, RouteMode], timedelta | None]()

    async def duration(
        self, provider: RoutesProvider, journey: Journey, mode: RouteMode, now: datetime
    ) -> timedelta | None:
        """As `RoutesProvider.duration`. What it raises isn't kept: it is asked again next time."""
        asked = _same_for(journey, mode)
        return await self._answers.get((asked, mode), now, lambda: provider.duration(asked, mode, now))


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
