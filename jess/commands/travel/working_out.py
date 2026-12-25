"""
When to leave and by which way (tech §3.7), for the time between two places.

From one to the next when they are close in time; else home in between, when there is time for that. A trip that can't
be made in time leaves as soon as you can, and says so. Without a time from Google Maps, none is made up.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from jess.commands.places.lookup import locate_home
from jess.commands.places.maps_key import places_with_key
from jess.commands.travel.between import Between, Key, Way
from jess.commands.travel.choosing import Choice, ModeReason, choose_mode, kilometers
from jess.commands.travel.rules import TravelMode
from jess.commands.travel.stops import PlaceOf, Stop
from jess.commands.travel.times import PASSING, Travel, Trip, Unknown, WhyUnknown, travel_time
from jess.providers.places import Position
from jess.providers.problems import ClientRefusedError, NotSignedInError, ProviderError
from jess.providers.routes import Moment

# With less time than this between two places, you go straight from one to the other
CLOSE = timedelta(hours=3)
# So near is the same place: another room, or the building beside it
SAME_KM = 0.15
_ROUNDED = timedelta(minutes=5)


@dataclass(frozen=True)
class Leg:
    """One trip. `why` and no times: there is none to write, and why."""

    at: datetime
    origin: str | None = None
    destination: str | None = None
    mode: TravelMode | None = None
    reason: ModeReason | None = None
    instead_of: TravelMode | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    why: WhyUnknown | None = None
    in_time: bool = True


class Whereabouts:
    """Where each address is, for as long as a piece of work lasts. What Google Maps doesn't know is remembered too."""

    def __init__(self) -> None:
        self._known: dict[str, Position | None] = {}

    async def position(self, travel: Travel, place: PlaceOf, near: Position | None) -> Position | Unknown:
        if place.position is not None:
            return place.position
        if place.address not in self._known:
            places = await places_with_key(travel.session, travel.client)
            if places is None:
                return Unknown(WhyUnknown.NO_KEY)
            lookup = uuid.uuid4()
            try:
                first = next(iter(await places.suggest(place.address, lookup, near=near)), None)
                self._known[place.address] = await places.locate(first.external_id, lookup) if first else None
            except NotSignedInError:
                return Unknown(WhyUnknown.NO_KEY)
            except ClientRefusedError:
                return Unknown(WhyUnknown.KEY_REFUSED)
            except ProviderError:
                return Unknown(WhyUnknown.NO_ANSWER)
        return self._known[place.address] or Unknown(WhyUnknown.PLACE_NOT_FOUND)


@dataclass(frozen=True)
class Ways:
    """Whoever asks holds `travel`'s memory and `whereabouts` from one question to the next."""

    travel: Travel
    whereabouts: Whereabouts
    home: str | None

    async def at_home(self) -> Position | Unknown:
        if self.home is None:
            return Unknown(WhyUnknown.NO_HOME)
        found = await locate_home(self.travel.session, self.travel.client, self.travel.home, self.home)
        if found is not None:
            return found
        no_key = await places_with_key(self.travel.session, self.travel.client) is None
        return Unknown(WhyUnknown.NO_KEY if no_key else WhyUnknown.HOME_NOT_FOUND)

    async def position(self, place: PlaceOf) -> Position | Unknown:
        if self.home is not None and _same_words(place.address, self.home):
            return await self.at_home()
        home = await self.at_home()
        return await self.whereabouts.position(self.travel, place, home if isinstance(home, Position) else None)

    async def choose(
        self, trip: Trip, asked: TravelMode | None = None, available: timedelta | None = None
    ) -> Choice | Unknown:
        """By the mode asked for, whatever it takes, or by your rules."""
        if asked is None:
            return await choose_mode(self.travel, trip, available)
        time = await travel_time(self.travel, trip, asked)
        if isinstance(time, Unknown):
            return time
        return Choice(time, None, in_time=available is None or time.total <= available)


async def work_out(ways: Ways, between: Between, asked: Mapping[Key, TravelMode]) -> dict[Key, Leg]:
    """A leg for each of its keys."""
    before, after = between.before, between.after
    if before is None or after is None:
        if after is None:
            return {} if before is None else {(before.anchor, Way.BACK): await _back(ways, before, asked)}
        if between.during:
            leg = Leg(after.starts_at, destination=after.address, why=WhyUnknown.DURING_ANOTHER, in_time=False)
        else:
            leg = await _there(ways, None, after, asked)
        return {(after.anchor, Way.THERE): leg}
    back_key, there_key = between.keys
    if after.starts_at - before.ends_at >= CLOSE and not _same_words(before.address, after.address):
        back, there = await _back(ways, before, asked), await _there(ways, None, after, asked)
        if _home_between(before, back, after, there):
            return {back_key: back, there_key: there}
        if (why := _not_yet(back, there)) is not None:
            return {
                key: Leg(leg.at, origin=leg.origin, destination=leg.destination, why=why)
                for key, leg in ((back_key, back), (there_key, there))
            }
    there = await _there(ways, before, after, asked)
    onward = WhyUnknown.SAME_PLACE if there.why is WhyUnknown.SAME_PLACE else WhyUnknown.ONWARD
    return {back_key: Leg(before.ends_at, origin=before.address, why=onward), there_key: there}


def _home_between(before: Stop, back: Leg, after: Stop, there: Leg) -> bool:
    """Both trips are known, or not needed, and the first is over when the second begins."""
    if any(leg.starts_at is None and leg.why is not WhyUnknown.SAME_PLACE for leg in (back, there)):
        return False
    return (back.ends_at or before.ends_at) <= (there.starts_at or after.starts_at)


def _not_yet(back: Leg, there: Leg) -> WhyUnknown | None:
    """Why it isn't known yet whether there is time for home: neither trip is then, so both are tried again together."""
    missing = [leg.why for leg in (back, there) if leg.why is not None and leg.why is not WhyUnknown.SAME_PLACE]
    return missing[0] if missing and PASSING.issuperset(missing) else None


async def _there(ways: Ways, before: Stop | None, stop: Stop, asked: Mapping[Key, TravelMode]) -> Leg:
    """From the place before, or home, to be there when it begins."""
    leg = Leg(stop.starts_at, origin=before.address if before else ways.home, destination=stop.address)
    now = ways.travel.now.replace(second=0, microsecond=0)
    earliest = max(now, before.ends_at) if before else now
    from_ = before and PlaceOf(before.address, before.position)
    to = PlaceOf(stop.address, stop.position)
    when, mode = Moment(stop.starts_at, arriving=True), asked.get((stop.anchor, Way.THERE))
    found = await _choice(ways, stop, (from_, to), when, mode, stop.starts_at - earliest)
    if isinstance(found, Unknown):
        return replace(leg, why=found.why)
    lasts, leg = _rounded(found.time.total), _told(leg, found)
    if not found.in_time:
        return replace(leg, starts_at=earliest, ends_at=earliest + lasts, in_time=False)
    return replace(leg, starts_at=max(earliest, stop.starts_at - lasts), ends_at=stop.starts_at)


async def _back(ways: Ways, stop: Stop, asked: Mapping[Key, TravelMode]) -> Leg:
    leg = Leg(stop.ends_at, origin=stop.address, destination=ways.home)
    from_, mode = PlaceOf(stop.address, stop.position), asked.get((stop.anchor, Way.BACK))
    found = await _choice(ways, stop, (from_, None), Moment(stop.ends_at), mode, None)
    if isinstance(found, Unknown):
        return replace(leg, why=found.why)
    return replace(_told(leg, found), starts_at=stop.ends_at, ends_at=stop.ends_at + _rounded(found.time.total))


async def _choice(  # noqa: PLR0913, PLR0917 - a trip, and what limits it
    ways: Ways,
    stop: Stop,
    ends: tuple[PlaceOf | None, PlaceOf | None],
    when: Moment,
    asked: TravelMode | None,
    available: timedelta | None,
) -> Choice | Unknown:
    """`ends`: None is home. Nothing is asked for a trip that couldn't be written."""
    one, other = (each.address if each else ways.home for each in ends)
    if one is not None and other is not None and _same_words(one, other):
        return Unknown(WhyUnknown.SAME_PLACE)
    if stop.goes_in is None:
        return Unknown(WhyUnknown.NOT_ALLOWED)
    origin, destination = [await ways.position(each) if each else await ways.at_home() for each in ends]
    if isinstance(origin, Unknown):
        return origin
    if isinstance(destination, Unknown):
        return destination
    if kilometers(origin, destination) <= SAME_KM:
        return Unknown(WhyUnknown.SAME_PLACE)
    return await ways.choose(Trip(origin, destination, when), asked, available)


def _told(leg: Leg, choice: Choice) -> Leg:
    return replace(leg, mode=choice.time.mode, reason=choice.reason, instead_of=choice.instead_of)


def _rounded(lasts: timedelta) -> timedelta:
    """Whole five minutes, as everything Jess plans."""
    return max(_ROUNDED, -(-lasts // _ROUNDED) * _ROUNDED)


def _same_words(one: str, other: str) -> bool:
    return one.casefold() == other.casefold()
