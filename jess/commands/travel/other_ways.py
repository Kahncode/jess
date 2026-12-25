"""How long one trip would take by each mode (features §7), so you can go another way for it. Asked now, never stored."""

from datetime import datetime, timedelta
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.secrets.client import SecretsClient
from jess.commands.travel.between import Way
from jess.commands.travel.changing import FoundTrip, find_trip
from jess.commands.travel.rules import TravelMode, read_travel_rules
from jess.commands.travel.stops import PlaceOf
from jess.commands.travel.times import Trip, Unknown, WhyUnknown, travel_time
from jess.commands.travel.working_out import Ways, rounded
from jess.commands.travel.writing import Known, ways_of
from jess.providers.places import Position
from jess.providers.routes import Moment

_MODES = (TravelMode.BIKE, TravelMode.TRANSIT, TravelMode.TAXI, TravelMode.WALKING)
_MINUTE = timedelta(minutes=1)


class TripWay(BaseModel):
    mode: TravelMode
    # On the way, waiting for public transport included, without `buffer_minutes`. None: not known
    minutes: int | None
    # Waiting for the taxi, or parking the bike
    buffer_minutes: int
    # When you would leave, the buffer counted
    leaves_at: datetime | None
    # Why it isn't known
    why: WhyUnknown | None


async def read_ways(
    session: AsyncSession, client: SecretsClient, known: Known, trip_id: UUID, now: datetime
) -> list[TripWay]:
    """Between the ends the trip has. One request to Google Maps for each mode, and none again within ten minutes."""
    found = await find_trip(session, trip_id, now)
    rules = await read_travel_rules(session)
    drives = TravelMode.DRIVING in (found.row.mode, rules.city_mode, rules.away_mode)
    ways = ways_of(session, client, known, found.home, now)
    trip = await _trip(ways, found)
    modes = (TravelMode.DRIVING, *_MODES) if drives else _MODES
    return [await _way(ways, found, trip, mode, now) for mode in modes]


async def _trip(ways: Ways, found: FoundTrip) -> Trip | Unknown:
    stop = found.stop
    if found.between.during:
        return Unknown(WhyUnknown.DURING_ANOTHER)
    if stop.goes_in is None:
        return Unknown(WhyUnknown.NOT_ALLOWED)
    there = await ways.position(PlaceOf(stop.address, stop.position))
    before = found.from_before
    other = await ways.position(PlaceOf(before.address, before.position)) if before else await ways.at_home()
    if not isinstance(there, Position):
        return there
    if not isinstance(other, Position):
        return other
    if found.way is Way.THERE:
        return Trip(other, there, Moment(stop.starts_at, arriving=True))
    return Trip(there, other, Moment(stop.ends_at))


async def _way(ways: Ways, found: FoundTrip, trip: Trip | Unknown, mode: TravelMode, now: datetime) -> TripWay:
    time = trip if isinstance(trip, Unknown) else await travel_time(ways.travel, trip, mode)
    if isinstance(time, Unknown):
        return TripWay(mode=mode, minutes=None, buffer_minutes=0, leaves_at=None, why=time.why)
    leaves_at = found.stop.ends_at
    if found.way is Way.THERE:
        before = found.from_before
        earliest = (
            max(now.replace(second=0, microsecond=0), before.ends_at)
            if before
            else now.replace(second=0, microsecond=0)
        )
        leaves_at = max(earliest, found.stop.starts_at - rounded(time.total))
    minutes, buffer = (-(-each // _MINUTE) for each in (time.route, time.buffer))
    return TripWay(mode=mode, minutes=minutes, buffer_minutes=buffer, leaves_at=leaves_at, why=None)
