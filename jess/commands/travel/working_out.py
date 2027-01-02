"""
When to leave and by which way (tech §3.7), for the time between two places.

From one to the next when they are close in time; else home in between, when there is time for that. A trip that can't
be made in time leaves as soon as you can, and says so. Without a time from Google Maps, none is made up.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from uuid import UUID

from jess.commands.places.lookup import locate_home
from jess.commands.places.maps_key import places_with_key
from jess.commands.travel.between import Between, Key, Way
from jess.commands.travel.choosing import Choice, ModeReason, choose_mode, kilometers
from jess.commands.travel.rules import TravelMode, read_travel_rules
from jess.commands.travel.stays import Stay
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
    # Of those from Google Maps
    origin_place_id: UUID | None = None
    destination_place_id: UUID | None = None
    mode: TravelMode | None = None
    reason: ModeReason | None = None
    instead_of: TravelMode | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    why: WhyUnknown | None = None
    in_time: bool = True


@dataclass(frozen=True)
class Ways:
    """Whoever asks holds `travel`'s memories from one question to the next."""

    travel: Travel
    home: str | None
    # On a trip: the day starts and ends there
    stay: Stay | None = None

    def on(self, stay: Stay | None) -> Ways:
        return replace(self, stay=stay)

    @property
    def at(self) -> PlaceOf | None:
        """Where the day starts and ends, as a place."""
        address = self.stay.address if self.stay else self.home
        return None if address is None else PlaceOf(address)

    async def at_start(self) -> Position | Unknown:
        """Where you stay on a trip, or home."""
        if self.stay is None or self.stay.address == self.home:
            return await self.at_home()
        return Unknown(WhyUnknown.NO_BASE) if self.at is None else await self.position(self.at)

    async def at_home(self) -> Position | Unknown:
        if self.home is None:
            return Unknown(WhyUnknown.NO_HOME)
        travel = self.travel
        found = await locate_home(travel.session, travel.client, travel.places, self.home, travel.now)
        if found is not None:
            return found
        no_key = await places_with_key(travel.session, travel.client) is None
        return Unknown(WhyUnknown.NO_KEY if no_key else WhyUnknown.HOME_NOT_FOUND)

    async def based(self, stop: Stop) -> Stop:
        """With where you are that day, when you leave or come back: at home for what is nearer to it than your stay."""
        if stop.stay is None or not stop.stay.or_home:
            return stop
        stay = replace(stop.stay, or_home=False)
        if stop.goes_in is None:
            return replace(stop, stay=stay)
        on = self.on(stay)
        home, base, there = await self.at_home(), await on.at_start(), await on.position(stop.place)
        if isinstance(home, Unknown) or isinstance(there, Unknown):
            return replace(stop, stay=stay)
        if isinstance(base, Unknown):
            # Nobody knows where you stay: what is in your city is from home
            near = base.why not in PASSING and (
                kilometers(home, there) <= (await read_travel_rules(self.travel.session)).city_radius_km
            )
        else:
            near = kilometers(home, there) < kilometers(base, there)
        return replace(stop, stay=None if near else stay)

    async def position(self, place: PlaceOf) -> Position | Unknown:
        if self.home is not None and place.is_same(PlaceOf(self.home)):
            return await self.at_home()
        try:
            return await self._ask(place) or Unknown(WhyUnknown.PLACE_NOT_FOUND)
        except NotSignedInError:
            return Unknown(WhyUnknown.NO_KEY)
        except ClientRefusedError:
            return Unknown(WhyUnknown.KEY_REFUSED)
        except ProviderError:
            return Unknown(WhyUnknown.NO_ANSWER)

    async def _ask(self, place: PlaceOf) -> Position | None:
        """By its ID at Google Maps, or else by its address, near where you are first."""
        travel = self.travel
        places = await places_with_key(travel.session, travel.client)
        if places is None:
            raise NotSignedInError
        if place.ref is not None:
            return await travel.places.at_id(places, place.ref, travel.now)
        # Where you stay is asked for as it is: near home, it would be another of the same name
        start = None if place == self.at else await self.at_start()
        near = start if isinstance(start, Position) else None
        return await travel.places.at_address(places, place.address, travel.now, near)

    async def choose(
        self, trip: Trip, asked: TravelMode | None = None, available: timedelta | None = None
    ) -> Choice | Unknown:
        """By the mode asked for, whatever it takes, or by your rules."""
        if asked is None:
            return await choose_mode(self.travel, trip, available, self.stay)
        time = await travel_time(self.travel, trip, asked)
        if isinstance(time, Unknown):
            return time
        return Choice(time, None, in_time=available is None or time.total <= available)


async def work_out(ways: Ways, between: Between, asked: Mapping[Key, TravelMode]) -> dict[Key, Leg]:
    """A leg for each of its keys."""
    before, after = [each and await ways.based(each) for each in (between.before, between.after)]
    if before is None or after is None:
        if after is None:
            return {} if before is None else {(before.anchor, Way.BACK): await _back(ways, before, asked)}
        if between.during:
            leg = replace(_leg(after.starts_at, None, after.place), why=WhyUnknown.DURING_ANOTHER, in_time=False)
        else:
            leg = await _there(ways, None, after, asked)
        return {(after.anchor, Way.THERE): leg}
    back_key, there_key = between.keys
    if _base(before) != _base(after):
        # You left or came back in between, by what isn't in your calendar
        return {back_key: await _back(ways, before, asked), there_key: await _there(ways, None, after, asked)}
    if after.starts_at - before.ends_at >= CLOSE and not before.place.is_same(after.place):
        back, there = await _back(ways, before, asked), await _there(ways, None, after, asked)
        if _home_between(before, back, after, there):
            return {back_key: back, there_key: there}
        if (why := _not_yet(back, there)) is not None:
            return {
                back_key: replace(_leg(before.ends_at, before.place, ways.on(before.stay).at), why=why),
                there_key: replace(_leg(after.starts_at, ways.on(after.stay).at, after.place), why=why),
            }
    there = await _there(ways, before, after, asked)
    onward = WhyUnknown.SAME_PLACE if there.why is WhyUnknown.SAME_PLACE else WhyUnknown.ONWARD
    return {back_key: replace(_leg(before.ends_at, before.place, None), why=onward), there_key: there}


def _base(stop: Stop) -> Stay | None:
    """Where the day is from. What you leave by is from home, as what comes before it: only the ways around differ."""
    return None if stop.stay is None or stop.stay.at_home else stop.stay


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
    ways = ways.on(stop.stay)
    from_ = before.place if before else None
    leg = _leg(stop.starts_at, from_ or ways.at, stop.place)
    now = ways.travel.now.replace(second=0, microsecond=0)
    earliest = max(now, before.ends_at) if before else now
    when, mode = Moment(stop.starts_at, arriving=True), asked.get((stop.anchor, Way.THERE))
    found = await _choice(ways, stop, (from_, stop.place), when, mode, stop.starts_at - earliest)
    if isinstance(found, Unknown):
        return replace(leg, why=found.why)
    lasts, leg = rounded(found.time.total), _told(leg, found)
    if not found.in_time:
        return replace(leg, starts_at=earliest, ends_at=earliest + lasts, in_time=False)
    return replace(leg, starts_at=max(earliest, stop.starts_at - lasts), ends_at=stop.starts_at)


async def _back(ways: Ways, stop: Stop, asked: Mapping[Key, TravelMode]) -> Leg:
    ways = ways.on(stop.stay)
    leg, mode = _leg(stop.ends_at, stop.place, ways.at), asked.get((stop.anchor, Way.BACK))
    found = await _choice(ways, stop, (stop.place, None), Moment(stop.ends_at), mode, None)
    if isinstance(found, Unknown):
        return replace(leg, why=found.why)
    return replace(_told(leg, found), starts_at=stop.ends_at, ends_at=stop.ends_at + rounded(found.time.total))


async def _choice(  # noqa: PLR0913, PLR0917 - a trip, and what limits it
    ways: Ways,
    stop: Stop,
    ends: tuple[PlaceOf | None, PlaceOf | None],
    when: Moment,
    asked: TravelMode | None,
    available: timedelta | None,
) -> Choice | Unknown:
    """`ends`: None is where the day starts and ends. Nothing is asked for a trip that couldn't be written."""
    one, other = (each or ways.at for each in ends)
    if one is not None and other is not None and one.is_same(other):
        return Unknown(WhyUnknown.SAME_PLACE)
    if stop.goes_in is None:
        return Unknown(WhyUnknown.NOT_ALLOWED)
    origin, destination = [await ways.position(each) if each else await ways.at_start() for each in ends]
    if isinstance(origin, Unknown):
        return origin
    if isinstance(destination, Unknown):
        return destination
    if kilometers(origin, destination) <= SAME_KM:
        return Unknown(WhyUnknown.SAME_PLACE)
    return await ways.choose(Trip(origin, destination, when), asked, available)


def _leg(at: datetime, origin: PlaceOf | None, destination: PlaceOf | None) -> Leg:
    """With no time yet."""
    return Leg(
        at,
        origin=origin and origin.address,
        destination=destination and destination.address,
        origin_place_id=origin and origin.place_id,
        destination_place_id=destination and destination.place_id,
    )


def _told(leg: Leg, choice: Choice) -> Leg:
    return replace(leg, mode=choice.time.mode, reason=choice.reason, instead_of=choice.instead_of)


def rounded(lasts: timedelta) -> timedelta:
    """Whole five minutes, as everything Jess plans."""
    return max(_ROUNDED, -(-lasts // _ROUNDED) * _ROUNDED)
