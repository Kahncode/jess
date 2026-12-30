"""The time math of repeating series (tech §3.2): month ends, summer time, and the dates a rule falls on."""

import calendar
from collections.abc import Iterator
from datetime import date, datetime, time, timedelta
from itertools import islice, pairwise
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given
from hypothesis import strategies as st

from jess.commands.series.rules import RuleError, Unit, after_done, check_rule, comes_at, slots

PARIS = ZoneInfo("Europe/Paris")
# Zones with summer time both ways round the year, and one whose change is 30 minutes
ZONES = [ZoneInfo(name) for name in ("Europe/Paris", "America/New_York", "Australia/Sydney", "Australia/Lord_Howe")]
DAYS = st.dates(min_value=date(2020, 1, 1), max_value=date(2040, 12, 31))
TIMES = st.times().map(lambda moment: moment.replace(second=0, microsecond=0))


def local(day: date, at: time, zone: ZoneInfo) -> datetime:
    return comes_at(day, at, zone).astimezone(zone)


def dates(rule: str, starts_on: date) -> Iterator[date]:
    return (day for day, _ in slots(rule, starts_on))


def test_a_weekly_series_keeps_its_local_time_across_both_summer_time_changes() -> None:
    sundays = list(islice(dates("FREQ=WEEKLY;BYDAY=SU", date(2027, 3, 21)), 33))  # to 31/10, both changes
    assert {local(day, time(9), PARIS).time() for day in sundays} == {time(9)}
    assert {comes_at(day, time(9), PARIS).hour for day in sundays} == {7, 8}  # in UTC, it moved
    assert local(date(2027, 3, 28), time(2, 30), PARIS).time() == time(3, 30)


@pytest.mark.parametrize(
    ("rule", "starts_on", "expected"),
    [
        (
            "FREQ=MONTHLY",
            date(2027, 1, 31),
            [date(2027, 1, 31), date(2027, 2, 28), date(2027, 3, 31), date(2027, 4, 30)],
        ),
        ("FREQ=MONTHLY;BYMONTHDAY=31", date(2028, 1, 31), [date(2028, 1, 31), date(2028, 2, 29), date(2028, 3, 31)]),
        ("FREQ=YEARLY", date(2028, 2, 29), [date(2028, 2, 29), date(2029, 2, 28), date(2030, 2, 28)]),
        (
            "FREQ=MONTHLY;BYMONTHDAY=15,31;COUNT=3",
            date(2027, 2, 1),
            [date(2027, 2, 15), date(2027, 2, 28), date(2027, 3, 15)],
        ),
    ],
)
def test_a_day_a_month_does_not_have_falls_on_its_last_day(rule: str, starts_on: date, expected: list[date]) -> None:
    assert list(islice(dates(rule, starts_on), len(expected) + 1))[: len(expected)] == expected


def test_a_rule_that_ends_after_a_number_of_times_counts_each_time_of_a_day() -> None:
    first, second, morning, evening = date(2027, 1, 4), date(2027, 1, 5), time(8), time(20)
    found = list(slots("FREQ=DAILY;COUNT=3", first, [morning, evening]))
    assert found == [(first, morning), (first, evening), (second, morning)]


def test_after_it_was_last_done_a_month_end_falls_on_the_last_day() -> None:
    assert after_done(date(2027, 1, 31), 1, Unit.MONTHS) == date(2027, 2, 28)


@pytest.mark.parametrize(
    "rule",
    [
        "FREQ=HOURLY",
        "FREQ=WEEKLY;BYHOUR=9",
        "FREQ=MONTHLY;BYMONTHDAY=31;BYSETPOS=1",
        "FREQ=WEEKLY;COUNT=3;UNTIL=20270101",
        "FREQ=WEEKLY;COUNT=0",
        "FREQ=WEEKLY;INTERVAL=0",
        "FREQ=MONTHLY;BYMONTHDAY=40",
        "FREQ=DAILY;BYMONTHDAY=31",
        "FREQ=WEEKLY;BYMONTHDAY=31",
        "FREQ=WEEKLY;BYDAY=XX",
        "FREQ=WEEKLY;FREQ=DAILY",
    ],
)
def test_a_rule_jess_does_not_take_is_refused(rule: str) -> None:
    with pytest.raises(RuleError):
        check_rule(rule)


@st.composite
def rules(draw: st.DrawFn) -> str:
    frequency = draw(st.sampled_from(["DAILY", "WEEKLY", "MONTHLY", "YEARLY"]))
    parts = [f"FREQ={frequency}", f"INTERVAL={draw(st.integers(1, 3))}"]
    if frequency == "WEEKLY":
        days = draw(st.lists(st.sampled_from(["MO", "TU", "WE", "TH", "FR", "SA", "SU"]), min_size=1, unique=True))
        parts.append(f"BYDAY={','.join(days)}")
    if frequency == "MONTHLY" and draw(st.booleans()):
        parts.append(f"BYMONTHDAY={','.join(map(str, draw(st.lists(st.integers(1, 31), min_size=1, unique=True))))}")
    return ";".join(parts)


@given(rule=rules(), starts_on=DAYS, at=TIMES, zone=st.sampled_from(ZONES))
def test_occurrences_never_fall_twice_on_one_local_time(rule: str, starts_on: date, at: time, zone: ZoneInfo) -> None:
    moments = [local(day, at, zone) for day in islice(dates(rule, starts_on), 60)]
    assert moments == sorted(set(moments))
    assert all(moment.date() >= starts_on for moment in moments)


@given(starts_on=DAYS, day=st.integers(1, 31), interval=st.integers(1, 12))
def test_a_monthly_series_never_skips_a_month(starts_on: date, day: int, interval: int) -> None:
    found = list(islice(dates(f"FREQ=MONTHLY;INTERVAL={interval};BYMONTHDAY={day}", starts_on), 40))
    months = [moment.year * 12 + moment.month for moment in found]
    assert all(later - earlier == interval for earlier, later in pairwise(months))
    assert all(moment.day == min(day, calendar.monthrange(moment.year, moment.month)[1]) for moment in found)


@given(day=DAYS, at=TIMES, zone=st.sampled_from(ZONES))
def test_occurrences_keep_their_local_time_across_summer_time(day: date, at: time, zone: ZoneInfo) -> None:
    wall = datetime.combine(day, at)
    before, after = (wall.replace(tzinfo=zone, fold=fold).utcoffset() for fold in (0, 1))
    assert before is not None
    assert after is not None
    moment = comes_at(day, at, zone)
    # A time in a gap moves forward by the gap; any other keeps its local time
    assert moment.astimezone(zone).replace(tzinfo=None) == wall + max(after - before, timedelta(0))
    # A time that happens twice is the first
    if after <= before:
        assert moment == min(wall.replace(tzinfo=zone, fold=fold).astimezone(ZoneInfo("UTC")) for fold in (0, 1))
