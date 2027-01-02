"""
Which way you would go, by your rules (tech §3.7), and why.

On a trip (features §7b), on foot when it is near, and by public transport. By bike only when you said there is one.

In your city, one mode, up to a distance; further or elsewhere, another. When that one has no way there, or doesn't get
you there in time, the other of the two if it may do, then on foot if it is near, and a taxi when nothing else does.
"""

from dataclasses import dataclass, replace
from datetime import timedelta
from enum import StrEnum
from math import asin, cos, radians, sin, sqrt

from jess.commands.places.lookup import locate_home
from jess.commands.settings import read_settings
from jess.commands.travel.rules import TravelMode, TravelRules
from jess.commands.travel.stays import Stay
from jess.commands.travel.times import Asking, Travel, TravelTime, Trip, Unknown, WhyUnknown, asking
from jess.providers.places import Position

_EARTH_KM = 6371


class ModeReason(StrEnum):
    IN_YOUR_CITY = "in_your_city"
    # Further than you go by your city's mode
    TOO_FAR = "too_far"
    OUTSIDE_YOUR_CITY = "outside_your_city"
    # On foot when it is near, else public transport: or the bike you said you have there
    ON_A_TRIP = "on_a_trip"
    # The usual mode (`Choice.instead_of`) doesn't get you there in time, or not at all
    USUAL_TOO_SLOW = "usual_too_slow"
    USUAL_HAS_NO_ROUTE = "usual_has_no_route"


@dataclass(frozen=True)
class Choice:
    time: TravelTime
    # None: you asked for this mode, for this trip alone
    reason: ModeReason | None
    # The mode your rules name for this trip, when it is another
    instead_of: TravelMode | None = None
    # No mode is quick enough: `time` is then the usual one's, or the quickest there is
    in_time: bool = True


async def choose_mode(
    travel: Travel, trip: Trip, available: timedelta | None = None, stay: Stay | None = None
) -> Choice | Unknown:
    """`available`: the time there is to get there, None when it doesn't matter. `stay`: on a trip."""
    asked = await asking(travel, trip)
    if isinstance(asked, Unknown):
        return asked
    distance = kilometers(asked.journey.origin, asked.journey.destination)
    usual = _on_a_trip(asked.rules, distance, stay) if stay else await _usual(asked, distance)
    if isinstance(usual, Unknown):
        return usual
    mode, reason = usual
    known: list[TravelTime] = []
    for each in (mode, *_others(mode, asked.rules, distance, TravelMode.TRANSIT if stay else asked.rules.away_mode)):
        time = await asked.time(each)
        if isinstance(time, TravelTime):
            known.append(time)
            if available is None or time.total <= available:
                return _chosen(time, usual, known)
        elif time.why is not WhyUnknown.NO_ROUTE:
            # It might have been the one: taking the next would be a guess
            return time
    if not known:
        return Unknown(WhyUnknown.NO_ROUTE)
    best = known[0] if known[0].mode is mode else min(known, key=lambda each: each.total)
    return replace(_chosen(best, (mode, reason), known), in_time=False)


def _chosen(time: TravelTime, usual: tuple[TravelMode, ModeReason], known: list[TravelTime]) -> Choice:
    mode, reason = usual
    if time.mode is mode:
        return Choice(time, reason)
    return Choice(time, ModeReason.USUAL_TOO_SLOW if known[0].mode is mode else ModeReason.USUAL_HAS_NO_ROUTE, mode)


def _on_a_trip(rules: TravelRules, distance: float, stay: Stay) -> tuple[TravelMode, ModeReason]:
    if distance <= rules.walking_up_to_km:
        return TravelMode.WALKING, ModeReason.ON_A_TRIP
    bike = stay.bike and distance <= rules.city_mode_up_to_km
    return TravelMode.BIKE if bike else TravelMode.TRANSIT, ModeReason.ON_A_TRIP


async def _usual(asked: Asking, distance: float) -> tuple[TravelMode, ModeReason] | Unknown:
    rules, travel = asked.rules, asked.travel
    if distance > rules.city_mode_up_to_km:
        return rules.away_mode, ModeReason.TOO_FAR
    address = (await read_settings(travel.session)).home_place
    if address is None:
        return Unknown(WhyUnknown.NO_HOME)
    home = await locate_home(travel.session, travel.client, travel.places, address, travel.now)
    if home is None:
        return Unknown(WhyUnknown.HOME_NOT_FOUND)
    ends = (asked.journey.origin, asked.journey.destination)
    if all(kilometers(home, end) <= rules.city_radius_km for end in ends):
        return rules.city_mode, ModeReason.IN_YOUR_CITY
    return rules.away_mode, ModeReason.OUTSIDE_YOUR_CITY


def _others(usual: TravelMode, rules: TravelRules, distance: float, further: TravelMode) -> list[TravelMode]:
    """What else may do, a taxi last. Never your city's mode where your rules rule it out: your bike isn't there."""
    walking = [TravelMode.WALKING] if distance <= rules.walking_up_to_km else []
    modes = [mode for mode in (further, *walking) if mode is not TravelMode.TAXI]
    return [mode for mode in dict.fromkeys([*modes, TravelMode.TAXI]) if mode is not usual]


def kilometers(one: Position, other: Position) -> float:
    """In a straight line."""
    north, east = radians(other.latitude - one.latitude), radians(other.longitude - one.longitude)
    across = cos(radians(one.latitude)) * cos(radians(other.latitude))
    return 2 * _EARTH_KM * asin(min(1, sqrt(sin(north / 2) ** 2 + across * sin(east / 2) ** 2)))
