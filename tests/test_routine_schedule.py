"""When a routine is next (features §10, tech §3.13), from your windows alone."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from jess.commands.routines.schedule import AtTime, Follows, FollowsHours, NamedHours, Schedule, YourHours
from jess.commands.scheduling.hours import Hours

ROME = ZoneInfo("Europe/Rome")
FIRST, WORK_END, WEEK_END, QUARTER_END = (FollowsHours(follows=each) for each in Follows)


def hours(*weekly: tuple[int, str, str], dates: tuple[dict[str, object], ...] = ()) -> Hours:
    given = [{"day": day, "starts": starts, "ends": ends} for day, starts, ends in weekly]
    return Hours.model_validate({"weekly": given, "dates": dates})


def at(day: int, hour: int, minute: int = 0) -> datetime:
    """In January 2027: the 4th is a Monday."""
    return datetime(2027, 1, day, hour, minute, tzinfo=ROME)


WORK = NamedHours(hours(*((day, "09:00", "18:00") for day in range(5))), ROME, work=True)
EVENINGS = NamedHours(hours(*((day, "19:00", "22:00") for day in (0, 1, 5))), ROME, work=False)
# Off on Tuesday the 5th
OFF = NamedHours(
    hours(*((day, "09:00", "18:00") for day in range(5)), dates=({"on": "2027-01-05", "ranges": []},)), ROME, work=True
)
NEW_YORK = NamedHours(hours((0, "09:00", "17:00")), ZoneInfo("America/New_York"), work=True)
QUARTER_FRIDAYS = AtTime.model_validate({"at": "10:00", "days": [4], "quarterly": True})
# Off for the whole of the last week of March
OFF_IN_MARCH = NamedHours(
    hours(
        *((day, "09:00", "18:00") for day in range(5)),
        dates=tuple({"on": f"2027-03-{day}", "ranges": []} for day in (29, 30, 31)),
    ),
    ROME,
    work=True,
)
FIRST_OF_MONTH = AtTime.model_validate({"at": "10:00", "days": [0, 5], "monthly": True})


@pytest.mark.parametrize(
    ("windows", "schedule", "after", "expected"),
    [
        ([WORK, EVENINGS], FIRST, at(4, 8), at(4, 9)),
        ([WORK, EVENINGS], FIRST, at(4, 9), at(5, 9)),
        # The evening isn't work, and a day without work ends with its last window
        ([WORK, EVENINGS], WORK_END, at(4, 9), at(4, 18)),
        ([WORK, EVENINGS], WORK_END, at(8, 18), at(9, 22)),
        # A day without a window has neither a brief nor a wrap
        ([OFF], FIRST, at(4, 12), at(6, 9)),
        ([OFF], WORK_END, at(4, 18), at(6, 18)),
        ([WORK], FIRST, at(8, 9), at(11, 9)),
        ([], FIRST, at(4, 8), None),
        ([], WEEK_END, at(4, 8), None),
        ([WORK, EVENINGS], WEEK_END, at(4, 8), at(8, 16)),
        ([WORK, EVENINGS], WEEK_END, at(8, 16), at(15, 16)),
        ([NEW_YORK], FIRST, at(4, 8), at(4, 15)),
        ([WORK], AtTime.model_validate({"at": "07:30", "days": [6]}), at(4, 8), at(10, 7, 30)),
        # The 2nd is the first Saturday, before any Monday
        # The last week of March has three days in the quarter, of which Monday the 29th is the first for work
        ([WORK, EVENINGS], QUARTER_END, at(4, 8), datetime(2027, 3, 29, 9, tzinfo=ROME)),
        ([WORK], QUARTER_END, datetime(2027, 3, 29, 9, tzinfo=ROME), datetime(2027, 6, 28, 9, tzinfo=ROME)),
        ([OFF_IN_MARCH], QUARTER_END, at(4, 8), datetime(2027, 3, 22, 9, tzinfo=ROME)),
        ([], QUARTER_END, at(4, 8), None),
        # That week has no Friday before April
        ([], QUARTER_FRIDAYS, at(4, 8), datetime(2027, 3, 26, 10, tzinfo=ROME)),
        ([], FIRST_OF_MONTH, at(1, 8), at(2, 10)),
        ([], FIRST_OF_MONTH, at(2, 10), datetime(2027, 2, 1, 10, tzinfo=ROME)),
    ],
)
def test_when_it_is_next(
    windows: list[NamedHours], schedule: Schedule, after: datetime, expected: datetime | None
) -> None:
    assert YourHours(ROME, tuple(windows)).next_time(schedule, after) == expected
