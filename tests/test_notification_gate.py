"""The gate and your quiet hours alone (tech §3.12, D162): what goes out at a moment, what waits, and until when."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid7

import pytest

from jess.commands.notifications.gate import AFTER_CHECK_IN, Candidate, Moment, judge
from jess.commands.notifications.quiet import quiet_times, quiet_until
from jess.commands.routines.schedule import NamedHours, YourHours
from jess.commands.scheduling.spans import Span
from jess.commands.time_off.away import Away, Period
from jess.commands.time_off.off import OffTimes
from jess.commands.time_off.rules import TimeOffRules
from jess.db.notification_models import NotificationKind, NotificationReason
from tests.test_routine_schedule import EVENINGS, NEW_YORK, OFF, ROME, WORK, at, hours

LATE = NamedHours(hours((4, "20:00", "00:00"), (5, "00:00", "02:00")), ROME, work=False)
SUNDAYS = NamedHours(hours((6, "02:30", "12:00")), ROME, work=False)


@pytest.mark.parametrize(
    ("windows", "now", "until"),
    [
        ([WORK, EVENINGS], at(4, 9), None),
        ([WORK, EVENINGS], at(4, 17, 59), None),
        # The end of a window is quiet, and so is the time between two
        ([WORK, EVENINGS], at(4, 18), at(4, 19)),
        ([WORK, EVENINGS], at(4, 22), at(5, 9)),
        # A day without a window, then a weekend
        ([OFF], at(4, 23), at(6, 9)),
        ([OFF], at(5, 12), at(6, 9)),
        ([WORK], at(8, 18), at(11, 9)),
        # Across midnight, one after the other
        ([LATE], at(8, 23, 59), None),
        ([LATE], at(9, 0), None),
        ([LATE], at(9, 2), at(15, 20)),
        # A window in its own time zone
        ([NEW_YORK], at(4, 12), at(4, 15)),
        ([NEW_YORK], at(4, 22, 30), None),
        # The clocks go forward over its start, then back over it
        ([SUNDAYS], datetime(2027, 3, 28, 1, 59, tzinfo=ROME), datetime(2027, 3, 28, 3, 30, tzinfo=ROME)),
        ([SUNDAYS], datetime(2027, 10, 31, 2, 29, tzinfo=ROME), datetime(2027, 10, 31, 2, 30, tzinfo=ROME)),
        ([SUNDAYS], datetime(2027, 10, 31, 2, 10, tzinfo=ROME, fold=1), None),
        # Without any window, nothing says when it is quiet
        ([], at(4, 3), None),
    ],
)
def test_it_is_quiet_outside_your_windows(windows: list[NamedHours], now: datetime, until: datetime | None) -> None:
    ends = quiet_until(YourHours(ROME, tuple(windows)), now.astimezone(UTC))
    assert ends == (until and until.astimezone(UTC))


def test_the_quiet_hours_of_a_week_are_what_your_windows_leave() -> None:
    def of(windows: list[NamedHours], now: datetime) -> list[tuple[datetime, datetime]]:
        return [(each.starts_at, each.ends_at) for each in quiet_times(YourHours(ROME, tuple(windows)), now)]

    # On a Friday night: the weekend it is in began that evening, and each weekday's ends the next morning
    assert of([WORK], at(8, 20)) == [
        (at(8, 18), at(11, 9)),
        *((at(day, 18), at(day + 1, 9)) for day in range(11, 15)),
        (at(15, 18), at(18, 9)),
    ]
    # A window past midnight is one
    assert of([LATE], at(8, 23)) == [(at(9, 2), at(15, 20))]
    assert of([], at(8, 20)) == []


NOW = at(4, 12)
HOUR = timedelta(hours=1)
OPEN = Moment(now=NOW)
NIGHT = replace(OPEN, quiet_until=NOW + 9 * HOUR)
FULL = replace(OPEN, left=0)
DECISION = Candidate(NotificationKind.DECISION, "card:plan.moves", NOW + 2 * HOUR, NOW)
FAILURE = replace(DECISION, kind=NotificationKind.FAILURE, sort="routine:brief")
REMINDER, CHECK_IN, TOGETHER = (
    Candidate(NotificationKind(each), None, None, NOW) for each in ("asked", "check_in", "together")
)
Why = NotificationReason
OFFICE, HOME = uuid7(), uuid7()
BACK = NOW + 24 * HOUR


def off(*spaces: UUID, lets: tuple[NotificationKind, ...] | None = None) -> Moment:
    """These are off now, of Work and Home. `lets`: what their rules let through, once confirmed."""
    rules = TimeOffRules() if lets is None else TimeOffRules(notifications=lets)
    span = Span(NOW - HOUR, BACK)
    periods = tuple(Period(each, span, rules) for each in spaces)
    return replace(OPEN, away=Away(periods=periods, off=OffTimes(spaces=frozenset({OFFICE, HOME}))))


OF_WORK = replace(DECISION, about=frozenset({OFFICE}))
OF_BOTH = replace(DECISION, about=frozenset({OFFICE, HOME}))


@pytest.mark.parametrize(
    ("candidate", "moment", "reason", "look_at"),
    [
        (DECISION, OPEN, Why.BEFORE_CHECK_IN, None),
        (DECISION, replace(OPEN, next_check_in=NOW + 3 * HOUR), Why.BEFORE_CHECK_IN, None),
        (DECISION, replace(OPEN, next_check_in=NOW + 2 * HOUR), Why.NEXT_CHECK_IN, NOW + 2 * HOUR + AFTER_CHECK_IN),
        # Its time passed in the night, and the check-in is now
        (
            replace(DECISION, decide_by=NOW - HOUR),
            replace(OPEN, next_check_in=NOW),
            Why.NEXT_CHECK_IN,
            NOW + AFTER_CHECK_IN,
        ),
        (DECISION, replace(OPEN, last_check_in=NOW + HOUR), Why.TOLD_AT_CHECK_IN, None),
        (DECISION, replace(OPEN, last_check_in=NOW - HOUR), Why.BEFORE_CHECK_IN, None),
        (FAILURE, replace(OPEN, next_check_in=NOW + HOUR), Why.FAILED, None),
        # At night
        (DECISION, NIGHT, Why.QUIET_HOURS, NIGHT.quiet_until),
        (FAILURE, NIGHT, Why.QUIET_HOURS, NIGHT.quiet_until),
        (TOGETHER, NIGHT, Why.QUIET_HOURS, NIGHT.quiet_until),
        (REMINDER, NIGHT, Why.ASKED, None),
        (CHECK_IN, NIGHT, Why.CHECK_IN, None),
        # Past your daily limit
        (FAILURE, FULL, Why.DAILY_LIMIT, None),
        (REMINDER, FULL, Why.ASKED, None),
        (CHECK_IN, FULL, Why.CHECK_IN, None),
        # Off: what is about the space waits, unless it is a failure, a reminder or what the rules let through
        (OF_WORK, off(OFFICE), Why.TIME_OFF, BACK),
        (OF_WORK, off(OFFICE, lets=(NotificationKind.DECISION,)), Why.BEFORE_CHECK_IN, None),
        (OF_WORK, off(HOME), Why.BEFORE_CHECK_IN, None),
        (OF_BOTH, off(OFFICE), Why.BEFORE_CHECK_IN, None),
        (replace(FAILURE, about=frozenset({OFFICE})), off(OFFICE), Why.FAILED, None),
        (replace(REMINDER, about=frozenset({OFFICE})), off(OFFICE), Why.ASKED, None),
        # About no space, it waits only when everything is off
        (DECISION, off(OFFICE), Why.BEFORE_CHECK_IN, None),
        (DECISION, off(OFFICE, HOME), Why.TIME_OFF, BACK),
        # What you turned off comes first
        (REMINDER, replace(OPEN, off=frozenset({NotificationKind.ASKED})), Why.KIND_OFF, None),
        (FAILURE, replace(NIGHT, less=frozenset({"routine:brief"})), Why.LESS_OF_THIS, None),
        (FAILURE, replace(OPEN, less=frozenset({"routine:wrap"})), Why.FAILED, None),
    ],
)
def test_the_gate(candidate: Candidate, moment: Moment, reason: Why, look_at: datetime | None) -> None:
    verdict = judge(candidate, moment)
    assert (verdict.reason, verdict.look_at) == (reason, look_at)
