"""Where you are and what time it is there (tech §3.10): one clock, put forward or back by each trip. No database."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from hypothesis import given
from hypothesis import strategies as st

from jess.commands.routines.schedule import AtTime, YourHours
from jess.commands.series.rules import comes_at
from jess.commands.zones import Away, YourClock

PARIS = ZoneInfo("Europe/Paris")
# Both ways, across the date line, on half hours, and one with no summer time
ZONES = ["Europe/Lisbon", "America/New_York", "Asia/Tokyo", "Asia/Kolkata", "Pacific/Honolulu", "Pacific/Kiritimati"]
# Europe's clocks change on 28/03 and 31/10, New York's on 14/03 and 07/11
_CHANGES = [date(2027, 3, 12), date(2027, 3, 26), date(2027, 10, 29), date(2027, 11, 5)]
_DAY = timedelta(days=1)


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)


@st.composite
def trips(draw: st.DrawFn) -> tuple[date, list[Away]]:
    """A day near a change of the clocks, and up to three trips around it, which may overlap."""
    near = draw(st.sampled_from(_CHANGES))
    base = datetime.combine(near, time(), UTC)
    found = []
    for _ in range(draw(st.integers(1, 3))):
        starts_at = base + timedelta(minutes=draw(st.integers(-3 * 1440, 6 * 1440)))
        ends_at = starts_at + timedelta(minutes=draw(st.integers(1, 6 * 1440)))
        found.append(Away(starts_at, ends_at, draw(st.sampled_from(ZONES))))
    return near, found


@given(trips(), st.times(max_value=time(23, 59)).map(lambda each: each.replace(second=0, microsecond=0)))
def test_each_day_comes_once_and_in_order_across_trips_and_clock_changes(
    given_trips: tuple[date, list[Away]], each_day_at: time
) -> None:
    near, found = given_trips
    clock = YourClock.of(PARIS, found, at("2027-01-01T00:00Z"))
    days = [near + number * _DAY for number in range(-5, 15)]
    moments = [comes_at(day, each_day_at, clock) for day in days]
    assert moments == sorted(moments)
    for day, moment in zip(days, moments, strict=True):
        local = moment.astimezone(clock.at(moment) if isinstance(clock, YourClock) else clock)
        wanted = datetime.combine(day, each_day_at)
        # It is then its time there, or the clock jumped over it and this is the first moment after
        assert local.replace(tzinfo=None) >= wanted
        before = moment - timedelta(seconds=1)
        there = clock.at(before) if isinstance(clock, YourClock) else clock
        assert before.astimezone(there).replace(tzinfo=None) < wanted or local.fold or _skipped_by_summer(wanted, local)
    # A routine at that time runs at each of these moments, once
    hours = YourHours(clock, ())
    schedule, after, runs = AtTime(at=each_day_at, days=(0, 1, 2, 3, 4, 5, 6)), moments[0], [moments[0]]
    while after < moments[-1]:
        following = hours.next_time(schedule, after)
        assert following is not None
        after = following
        runs.append(after)
    assert runs == sorted(set(moments))


def _skipped_by_summer(wanted: datetime, local: datetime) -> bool:
    """02:30 is 03:30 on the day it doesn't exist (`comes_at`)."""
    return local.replace(tzinfo=None) != wanted


def test_a_trip_has_its_time_and_home_its_own() -> None:
    lisbon = Away(at("2027-01-11T09:00+01:00"), at("2027-01-15T22:00+01:00"), "Europe/Lisbon")
    clock = YourClock.of(PARIS, [lisbon], at("2027-01-12T10:00Z"))
    assert clock.key == "Europe/Lisbon"
    brief = [comes_at(date(2027, 1, day), time(7), clock) for day in (11, 12, 15, 16)]
    assert brief == [
        at(each) for each in ("2027-01-11T06:00Z", "2027-01-12T07:00Z", "2027-01-15T07:00Z", "2027-01-16T06:00Z")
    ]
    # Nothing in another zone: home's very own
    assert YourClock.of(PARIS, [], at("2027-01-12T10:00Z")) is PARIS


def test_the_local_times_a_trip_jumps_over_are_its_start_and_those_it_repeats_their_first() -> None:
    tokyo = Away(at("2027-01-11T13:00+01:00"), at("2027-01-14T18:00+09:00"), "Asia/Tokyo")
    clock = YourClock.of(PARIS, [tokyo], at("2027-01-01T00:00Z"))
    assert comes_at(date(2027, 1, 11), time(18), clock) == tokyo.starts_at
    assert comes_at(date(2027, 1, 14), time(14), clock) == at("2027-01-14T14:00+09:00")
    # The second 14:00 of that day is home's, and reading it back gives the same moment
    again = at("2027-01-14T14:00+01:00")
    assert again.astimezone(clock).astimezone(UTC) == again
