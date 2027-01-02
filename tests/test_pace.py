"""How long things take and how much gets done, from what was seen alone (tech §3.8, §3.9; D201, D202)."""

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from math import isfinite
from uuid import UUID

import pytest
from hypothesis import given
from hypothesis import strategies as st

from jess.commands.items.common import Mode, Took
from jess.commands.pace.amounts import DaySeen, Piece, learn_amounts
from jess.commands.pace.happened import Finish, Task, Time, What, what_happened
from jess.commands.pace.ratios import LEAST, MOST, Finished, Ratios, corrected, learn_ratios

MONDAY = date(2027, 1, 4)
BOOK, HOUSE = UUID(int=1), UUID(int=2)
LIMIT = 480


def wrote(day: date, planned: int, took: Took | None = None, project: UUID | None = BOOK, said: int = 60) -> Finished:
    return Finished(day, Mode.DEEP, project, said, planned, planned, took)


def test_each_week_plans_writing_closer_to_the_half_as_long_again_it_takes() -> None:
    seen: list[Finished] = []
    planned = []
    for week in range(10):
        monday = MONDAY + week * timedelta(days=7)
        planned.append(length := corrected(60, learn_ratios(seen, monday).of(Mode.DEEP, BOOK)))
        # It takes 90: you say so while the time it had was clearly too short
        said = Took.LONGER if length < 80 else Took.ABOUT_RIGHT
        seen += [wrote(monday + timedelta(days=day), length, said) for day in range(3)]
    assert planned[0] == 60 < planned[1]
    assert planned == sorted(planned)
    assert 80 <= planned[-1] <= 95


def test_one_very_late_task_makes_what_comes_at_most_a_fifth_longer() -> None:
    late = Finished(MONDAY, Mode.DEEP, BOOK, 60, 2400, 2400, resized=True)
    learned = learn_ratios([late], MONDAY)
    for mode, project in ((Mode.DEEP, BOOK), (Mode.DEEP, HOUSE), (Mode.ADMIN, None), (None, None)):
        assert 1 < learned.of(mode, project) <= 1.2
    assert 0 < learned.buffer <= 0.1


def test_a_project_with_little_of_its_own_leans_on_its_mode_and_a_mode_on_everything() -> None:
    days = [MONDAY + timedelta(days=each) for each in range(12)]
    slow = [Finished(day, Mode.DEEP, BOOK, 60, 90, 90, resized=True) for day in days]
    quick = Finished(days[-1], Mode.DEEP, HOUSE, 60, 60, 60, Took.ABOUT_RIGHT)
    learned = learn_ratios([*slow, quick], days[-1])
    assert 1 < learned.of(Mode.ADMIN, None) == learned.everything.ratio
    assert 1 < learned.of(Mode.DEEP, HOUSE) < learned.of(Mode.DEEP, None) < learned.of(Mode.DEEP, BOOK) < 1.5


minutes = st.integers(0, 100_000)
signals = st.builds(
    lambda planned, share, **more: Finished(planned=planned, spent=int(planned * share), **more),
    planned=minutes,
    share=st.floats(0, 1),
    day=st.dates(date(2020, 1, 1), date(2030, 1, 1)),
    mode=st.none() | st.sampled_from(Mode),
    project_id=st.sampled_from([None, BOOK, HOUSE]),
    said=st.none() | st.integers(1, 100_000),
    took=st.none() | st.sampled_from(Took),
    resized=st.booleans(),
)


@given(st.lists(signals, max_size=30), st.integers(1, 100_000))
def test_whatever_is_seen_every_ratio_stays_within_its_bounds(seen: list[Finished], said: int) -> None:
    learned = learn_ratios(seen, MONDAY)
    for each in (learned.everything, *learned.modes.values(), *learned.projects.values()):
        assert isfinite(each.ratio)
        assert LEAST <= each.ratio <= MOST
        assert isfinite(each.spread)
        assert 1 <= corrected(said, each.ratio) <= said * MOST + 5
    assert 0 <= learned.buffer <= 0.2


@given(
    st.lists(
        st.builds(
            DaySeen,
            day=st.dates(date(2026, 6, 1), MONDAY),
            meetings=st.integers(0, 1440),
            pieces=st.lists(st.builds(Piece, st.integers(0, 2000), st.booleans(), st.sampled_from(Mode))).map(tuple),
        ),
        max_size=20,
    ),
    st.integers(5, 1440),
)
def test_what_gets_done_is_never_over_the_daily_limit(days: list[DaySeen], limit: int) -> None:
    learned = learn_amounts(days, limit, 0.1, {}, MONDAY)
    for each in (learned.day, *learned.weekdays.values(), *learned.modes.values()):
        assert 0 <= each.minutes <= limit


def weeks(make: Callable[[date], DaySeen]) -> list[DaySeen]:
    return [make(MONDAY + timedelta(days=7 * week + day)) for week in range(4) for day in range(5)]


def usual(days: list[DaySeen]) -> int:
    return learn_amounts(days, LIMIT, 0, {}, days[-1].day).day.minutes


def test_days_that_slip_lower_what_a_day_holds_and_days_all_done_dont() -> None:
    slipping = weeks(lambda day: DaySeen(day, 60, (Piece(240, done=True), Piece(180, done=False))))
    assert 300 <= usual(slipping) < 400
    # Little was planned, and all of it done: no more was asked
    assert usual(weeks(lambda day: DaySeen(day, 0, (Piece(60, done=True),)))) == LIMIT
    # One thing not done on an empty day says little of how much fits
    assert usual([DaySeen(MONDAY, 0, (Piece(30, done=False),))]) > LIMIT * 0.95
    # Mondays that slip say more of Mondays
    mondays = [each for each in slipping if each.day.weekday() == 0]
    learned = learn_amounts(mondays, LIMIT, 0, {}, slipping[-1].day)
    assert learned.weekdays[0].minutes <= learned.day.minutes < LIMIT


AT = datetime(2027, 1, 4, 9, tzinfo=UTC)
HOUR = timedelta(hours=1)


def time(starts: int, slipped: What | None = None) -> Time:
    return Time(UUID(int=starts), BOOK, AT + starts * HOUR, AT + (starts + 1) * HOUR, slipped)


@pytest.mark.parametrize(
    ("times", "done", "worked", "spent"),
    [
        pytest.param([time(0)], 0.5, [0], 30, id="within its time"),
        pytest.param([time(0, What.SLIPPED), time(48)], 49, [48], 60, id="a time that slipped was no work"),
        pytest.param([time(0, What.SLIPPED)], 10, [0], 60, id="ticked that evening"),
        pytest.param([time(0, What.SLIPPED)], 40, [], 0, id="done without a time, days later"),
        pytest.param([time(0), time(5)], 3, [0], 60, id="a time still to come isn't its own"),
    ],
)
def test_the_time_a_task_took(times: list[Time], done: float, worked: list[int], spent: int) -> None:
    task = Task(BOOK, Mode.DEEP, None, 60, splittable=False)
    happened = what_happened(Finish(task, AT + done * HOUR), times)
    assert [each.block_id.int for each in happened.worked] == worked
    assert happened.spent == spent


def test_nothing_seen_changes_nothing() -> None:
    assert corrected(47, Ratios().of(Mode.DEEP, BOOK)) == 47
    assert Ratios().buffer == 0
    assert learn_amounts([], LIMIT, 0.1, {}, MONDAY).day.minutes == LIMIT
