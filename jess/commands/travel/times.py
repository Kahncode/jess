"""How long a trip takes by one mode (tech §3.7). Without a key, a position or an answer it isn't known: never a guess."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.places.maps_key import routes_with_key
from jess.commands.places.memory import PlaceMemory
from jess.commands.secrets.client import SecretsClient
from jess.commands.travel.memory import RouteMemory
from jess.commands.travel.rules import TravelMode, TravelRules, read_travel_rules
from jess.providers.places import Position
from jess.providers.problems import ClientRefusedError, NotSignedInError, ProviderError
from jess.providers.routes import Journey, Moment, NoTimetableError, RouteMode, RoutesProvider


class WhyUnknown(StrEnum):
    """Why a trip has no time. Stored with it (`travel_blocks`): never rename one."""

    NO_KEY = "no_key"
    # The key no longer works: its setup's test says why
    KEY_REFUSED = "key_refused"
    NO_ANSWER = "no_answer"
    # An address kept as typed: nobody knows where it is
    NO_POSITION = "no_position"
    # Your rules start from your city, and Settings has no home
    NO_HOME = "no_home"
    # You are on a trip, and didn't say where you stay
    NO_BASE = "no_base"
    # Google Maps doesn't know home's address, or didn't answer
    HOME_NOT_FOUND = "home_not_found"
    # Google Maps finds no such place, or no longer knows its ID
    PLACE_NOT_FOUND = "place_not_found"
    # There is no way to go by this mode
    NO_ROUTE = "no_route"
    # Public transport isn't known that far ahead, or that long ago
    NO_TIMETABLE = "no_timetable"
    # It is during another appointment somewhere else
    DURING_ANOTHER = "during_another"
    # You didn't allow travel time in the account's main calendar, or there is no account to write it in
    NOT_ALLOWED = "not_allowed"
    # The calendar couldn't be written: tried again
    NOT_WRITTEN = "not_written"
    # Known, and there is nothing to write: it is where you are already, or you go straight on to the next place
    SAME_PLACE = "same_place"
    ONWARD = "onward"


# Nothing is missing then: no trip is needed
NO_TRIP = frozenset({WhyUnknown.SAME_PLACE, WhyUnknown.ONWARD})
# Another try may do better
PASSING = frozenset({WhyUnknown.NO_ANSWER, WhyUnknown.KEY_REFUSED, WhyUnknown.HOME_NOT_FOUND, WhyUnknown.NOT_WRITTEN})


@dataclass(frozen=True)
class Unknown:
    why: WhyUnknown


@dataclass(frozen=True)
class TravelTime:
    mode: TravelMode
    # On the way, and waiting for public transport
    route: timedelta
    # Waiting for the taxi, or parking the bike
    buffer: timedelta

    @property
    def total(self) -> timedelta:
        return self.route + self.buffer


@dataclass(frozen=True)
class Trip:
    """An end is None while nobody knows where it is, as for an address you typed."""

    origin: Position | None
    destination: Position | None
    when: Moment


@dataclass(frozen=True)
class Travel:
    """What a question about travel needs. Whoever asks holds `memory` and `places` from one to the next."""

    session: AsyncSession
    client: SecretsClient
    memory: RouteMemory
    places: PlaceMemory
    now: datetime


@dataclass(frozen=True)
class Asking:
    """A trip that can be asked about."""

    travel: Travel
    provider: RoutesProvider
    rules: TravelRules
    journey: Journey

    async def time(self, mode: TravelMode) -> TravelTime | Unknown:
        by = RouteMode.DRIVING if mode is TravelMode.TAXI else RouteMode(mode)
        try:
            route = await self.travel.memory.duration(self.provider, self.journey, by, self.travel.now)
        except NoTimetableError:
            return Unknown(WhyUnknown.NO_TIMETABLE)
        except NotSignedInError:
            return Unknown(WhyUnknown.NO_KEY)
        except ClientRefusedError:
            return Unknown(WhyUnknown.KEY_REFUSED)
        except ProviderError:
            return Unknown(WhyUnknown.NO_ANSWER)
        if route is None:
            return Unknown(WhyUnknown.NO_ROUTE)
        buffers = {
            TravelMode.TAXI: self.rules.taxi_pickup_minutes,
            TravelMode.BIKE: self.rules.bike_parking_minutes,
        }
        return TravelTime(mode, route, timedelta(minutes=buffers.get(mode, 0)))


async def asking(travel: Travel, trip: Trip) -> Asking | Unknown:
    if trip.origin is None or trip.destination is None:
        return Unknown(WhyUnknown.NO_POSITION)
    provider = await routes_with_key(travel.session, travel.client)
    if provider is None:
        return Unknown(WhyUnknown.NO_KEY)
    journey = Journey(trip.origin, trip.destination, trip.when)
    return Asking(travel, provider, await read_travel_rules(travel.session), journey)


async def travel_time(travel: Travel, trip: Trip, mode: TravelMode) -> TravelTime | Unknown:
    """How long this trip takes by this mode."""
    asked = await asking(travel, trip)
    return asked if isinstance(asked, Unknown) else await asked.time(mode)
