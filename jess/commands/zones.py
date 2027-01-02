"""
Where you are, and what time it is there (tech §3.10): the one place that says it.

`current_zone` is the time zone of whatever follows you: your windows, your series, your routines, your reminders, your
quiet hours, and what today is. It is home's, or the one of a trip you said yes to while it lasts. What has a zone of
its own, such as a bank's hours, never asks it.

With trips, it is one clock for all of time (`YourClock`), put forward or back as each begins and ends. So a date months
ahead has the time it will have where you will be, and each local time is one moment:

- **Travelling east,** the local times jumped over are the moment of the jump: nothing due then is lost.
- **Travelling west,** the local times that come again are the first ones: nothing due then is asked twice.

`jess_your_moment` is the same rule in the database, for the wakes of reminders.
"""

from bisect import bisect_right
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import NamedTuple, Self, override
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError
from jess.commands.settings import read_settings
from jess.db.trip_models import Trip

_NEVER = datetime.max.replace(tzinfo=UTC)
# No clock is further from UTC
_FURTHEST = timedelta(hours=15)


class NoTimeZoneError(CommandError):
    code = "no_time_zone"

    def __init__(self) -> None:
        super().__init__("Your home time zone isn't set: set it first, or give it a time zone of its own")


class Away(NamedTuple):
    """A trip's time zone, from a moment to another. No end: until you are back."""

    starts_at: datetime
    ends_at: datetime | None
    zone: str


class YourClock(ZoneInfo):
    """
    Home's time zone, but for the trips, where it is theirs. When two are on, it is the one that began last.

    A `ZoneInfo`, so whatever takes a zone takes it. Its `key` is that of the zone you are in now: for words, and never
    for a date of another time.
    """

    _begins: list[datetime]
    _zones: list[ZoneInfo]
    _now: ZoneInfo

    @classmethod
    def of(cls, home: ZoneInfo, trips: Iterable[Away], now: datetime) -> ZoneInfo:
        """Home's own zone when no trip is in another."""
        trips = sorted(trips, key=lambda each: (each.starts_at, each.ends_at or _NEVER, each.zone))
        turns = sorted({at for each in trips for at in (each.starts_at, each.ends_at) if at is not None})
        begins, zones = list[datetime](), [home]
        for turn in turns:
            on = [each for each in trips if each.starts_at <= turn and (each.ends_at is None or turn < each.ends_at)]
            zone = ZoneInfo(on[-1].zone) if on else home
            if zone.key != zones[-1].key:
                begins.append(turn.astimezone(UTC))
                zones.append(zone)
        if not begins:
            return home
        clock: Self = cls.no_cache(home.key)
        clock._begins, clock._zones = begins, zones
        clock._now = clock.at(now)
        return clock

    @property
    @override
    def key(self) -> str:  # pyright: ignore[reportIncompatibleVariableOverride] - as `ZoneInfo.key`, read only
        return self._now.key

    def at(self, moment: datetime) -> ZoneInfo:
        """The time zone you are in at a moment."""
        return self._zones[bisect_right(self._begins, moment.astimezone(UTC))]

    def turns(self) -> list[tuple[datetime, str]]:
        """The moments it is put forward or back, each with the zone from then on."""
        return [(at, zone.key) for at, zone in zip(self._begins, self._zones[1:], strict=True)]

    @override
    def fromutc(self, dt: datetime, /) -> datetime:
        moment = dt.replace(tzinfo=UTC)
        local = moment.astimezone(self.at(moment)).replace(tzinfo=self, fold=0)
        # The second time the clock says this
        return local if self._moment(local) == moment else local.replace(fold=1)

    @override
    def utcoffset(self, dt: datetime | None, /) -> timedelta | None:
        if dt is None:
            return None
        return dt.replace(tzinfo=None) - self._moment(dt).replace(tzinfo=None)

    @override
    def dst(self, dt: datetime | None, /) -> timedelta | None:
        return None if dt is None else self._moment(dt).astimezone(self.at(self._moment(dt))).dst()

    @override
    def tzname(self, dt: datetime | None, /) -> str | None:
        return None if dt is None else self._moment(dt).astimezone(self.at(self._moment(dt))).tzname()

    @override
    def __reduce__(self) -> tuple[type[ZoneInfo], tuple[str]]:
        msg = "A clock that follows you is never stored: store the moment, or a zone"
        raise TypeError(msg)

    def _moment(self, local: datetime) -> datetime:
        """In UTC: the first moment the clock says it, or the last with `fold=1`; that of the jump over it."""
        found: datetime | None = None
        # Those that ended before any clock said it are left out
        first = bisect_right(self._begins, local.replace(tzinfo=UTC) - _FURTHEST)
        for number, zone in enumerate(self._zones[first:], first):
            begins = self._begins[number - 1] if number else None
            ends = self._begins[number] if number < len(self._begins) else None
            moment = local.replace(tzinfo=zone).astimezone(UTC)
            if ends is not None and moment >= ends:
                continue
            if begins is None or moment >= begins:
                found = moment
            elif found is None:
                found = begins
            if not local.fold:
                break
        assert found is not None  # noqa: S101 - the last zone has no end
        return found


async def home_zone(session: AsyncSession) -> ZoneInfo:
    """Where you live, or your device's while you didn't say. For trips alone: what follows you asks `current_zone`."""
    settings = await read_settings(session)
    if (name := settings.home_time_zone or settings.time_zone) is None:
        raise NoTimeZoneError
    return ZoneInfo(name)


async def current_zone(session: AsyncSession) -> ZoneInfo:
    """Where "follows me" is, at any moment. Never a guess: refused while Jess doesn't know where home is."""
    return await _with_trips(session, await home_zone(session))


async def zone_or_utc(session: AsyncSession) -> ZoneInfo:
    """For what doesn't decide anything, such as a card's words: your busy time is refused without a time zone."""
    try:
        return await current_zone(session)
    except NoTimeZoneError:
        return ZoneInfo("UTC")


async def _with_trips(session: AsyncSession, home: ZoneInfo) -> ZoneInfo:
    from jess.commands.series import clock  # noqa: PLC0415 - the series' commands use the zones

    trips = await session.execute(select(Trip.starts_at, Trip.ends_at, Trip.time_zone).where(~Trip.home_time))
    return YourClock.of(home, [Away(*each) for each in trips], clock.now())
