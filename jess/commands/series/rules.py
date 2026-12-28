"""
The time math of repeating series (tech §3.2, D55, D58): which dates and times a series falls on, and the moment each comes.

Pure functions, with no database. A rule on a schedule is an RFC 5545 RRULE without its start or times of day, which
are separate: `python-dateutil` computes the dates, and Jess adds its own rules on top.

- **Month ends:** a day of the month that a month doesn't have falls on its last day (the 31st is 30/04, 29/02 is
  28/02 in other years); RFC 5545 skips such months.
- **Summer time:** a local time that doesn't exist that day moves forward by the gap (02:30 becomes 03:30); a local
  time that happens twice is the first. Two times of one day may so come at one moment: they stay two.
"""

from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime, time
from enum import StrEnum
from itertools import islice
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta
from dateutil.rrule import rrule, rruleset, rrulestr

RULE_LENGTH = 500
# The parts a rule may have: the times of day are the series' own, so no BYHOUR, BYMINUTE or BYSECOND
_PARTS = frozenset({"FREQ", "INTERVAL", "BYDAY", "BYMONTHDAY", "BYMONTH", "BYSETPOS", "COUNT", "UNTIL", "WKST"})
_FREQUENCIES = frozenset({"DAILY", "WEEKLY", "MONTHLY", "YEARLY"})
# Every month has these days; a later one falls on the month's last day when the month doesn't have it
_SHORTEST_MONTH = 28


# A day and a local time of it, or no time: sometime that day. What tells a series' occurrences apart
type Slot = tuple[date, time | None]


class RuleError(ValueError):
    """A rule Jess doesn't take: its message says why, in plain words."""


class Unit(StrEnum):
    DAYS = "days"
    WEEKS = "weeks"
    MONTHS = "months"
    YEARS = "years"


def _parts(rule: str) -> dict[str, str]:
    parts: dict[str, str] = {}
    for part in rule.upper().removeprefix("RRULE:").split(";"):
        name, sep, value = part.partition("=")
        if not sep or not value or name not in _PARTS or name in parts:
            msg = f"The rule has a part I don't take: {part or 'an empty one'}"
            raise RuleError(msg)
        parts[name] = value
    if parts.get("FREQ") not in _FREQUENCIES:
        msg = "The rule repeats daily, weekly, monthly or yearly: its times of day are set apart"
        raise RuleError(msg)
    if "BYMONTHDAY" in parts and parts["FREQ"] in {"DAILY", "WEEKLY"}:
        # RFC 5545 would skip the months without the day: a monthly rule falls on their last day instead
        msg = "A rule on days of the month repeats monthly or yearly"
        raise RuleError(msg)
    for name in ("INTERVAL", "COUNT"):
        if name in parts and not (parts[name].isascii() and parts[name].isdigit() and int(parts[name]) > 0):
            msg = f"The rule's {name} is a whole number, 1 or more"
            raise RuleError(msg)
    if "COUNT" in parts and "UNTIL" in parts:
        msg = "The rule ends after a number of times or on a date, not both"
        raise RuleError(msg)
    if "UNTIL" in parts and not (len(parts["UNTIL"]) == 8 and parts["UNTIL"].isdigit()):  # noqa: PLR2004 - YYYYMMDD
        msg = "The rule ends on a date, written YYYYMMDD"
        raise RuleError(msg)
    return parts


def _with_start_date(parts: dict[str, str], starts_on: date) -> dict[str, str]:
    """A monthly or yearly rule with no day of its own falls on the start's day, written out so it can be clamped."""
    if "BYDAY" in parts or "BYMONTHDAY" in parts:
        return parts
    filled = dict(parts)
    if parts["FREQ"] in {"MONTHLY", "YEARLY"}:
        filled["BYMONTHDAY"] = str(starts_on.day)
    if parts["FREQ"] == "YEARLY" and "BYMONTH" not in parts:
        filled["BYMONTH"] = str(starts_on.month)
    return filled


def _clamped(parts: dict[str, str]) -> list[dict[str, str]]:
    """
    The rule as rules RFC 5545 computes with no month skipped: a late day of the month becomes the last of 28 to it.

    `BYMONTHDAY=31` becomes `BYMONTHDAY=28,29,30,31;BYSETPOS=-1`, taken in each month apart for a yearly rule, so the
    set's last is that month's.
    """
    if "BYMONTHDAY" not in parts or "BYDAY" in parts or parts["FREQ"] not in {"MONTHLY", "YEARLY"}:
        return [parts]
    try:
        days = [int(day) for day in parts["BYMONTHDAY"].split(",")]
    except ValueError as error:
        msg = "The rule's days of the month are numbers"
        raise RuleError(msg) from error
    if not all(1 <= abs(day) <= 31 for day in days):  # noqa: PLR2004 - the longest month
        msg = "The rule's days of the month are 1 to 31, or -1 to -31 from the end"
        raise RuleError(msg)
    late = sorted({day for day in days if day > _SHORTEST_MONTH})
    if not late:
        return [parts]
    if "BYSETPOS" in parts:
        msg = "The rule picks among days that a month may not have: give the days without BYSETPOS"
        raise RuleError(msg)
    rules: list[dict[str, str]] = []
    if kept := [day for day in days if day <= _SHORTEST_MONTH]:
        rules.append(parts | {"BYMONTHDAY": ",".join(map(str, kept))})
    months = parts.get("BYMONTH", ",".join(map(str, range(1, 13)))).split(",")
    for day in late:
        last_of = {"BYMONTHDAY": ",".join(map(str, range(_SHORTEST_MONTH, day + 1))), "BYSETPOS": "-1"}
        if parts["FREQ"] == "MONTHLY":
            rules.append(parts | last_of)
        else:
            rules.extend(parts | last_of | {"BYMONTH": month} for month in months)
    return rules


def check_rule(rule: str) -> str:
    """The rule, normalised, if Jess takes it; a `RuleError` saying why otherwise."""
    parts = _parts(rule)
    for computed in _clamped(_with_start_date(parts, date(2000, 1, 31))):
        try:
            _compiled(computed, date(2000, 1, 31))
        except (ValueError, TypeError) as error:
            msg = f"The rule can't be read: {error}"
            raise RuleError(msg) from error
    normalised = ";".join(f"{name}={value}" for name, value in parts.items())
    if len(normalised) > RULE_LENGTH:
        msg = f"The rule is longer than {RULE_LENGTH} characters"
        raise RuleError(msg)
    return normalised


def _compiled(parts: dict[str, str], starts_on: date) -> rrule:
    body = ";".join(f"{name}={value}" for name, value in parts.items() if name != "COUNT")
    compiled = rrulestr(body, dtstart=datetime.combine(starts_on, time()))
    assert isinstance(compiled, rrule)  # noqa: S101 - one rule, never a set
    return compiled


def slots(rule: str, starts_on: date, times: Sequence[time] = (), after: date | None = None) -> Iterator[Slot]:
    """
    The days the rule falls on from `starts_on`, each at every one of `times`, in order; only days later than `after`.

    The rule's `COUNT` is how many times it comes, not on how many days, and counts from `starts_on` whatever `after`.
    """
    parts = _parts(rule)
    union = rruleset()
    for computed in _clamped(_with_start_date(parts, starts_on)):
        union.rrule(_compiled(computed, starts_on))
    found: Iterator[Slot] = ((moment.date(), at) for moment in union for at in times or (None,))
    if "COUNT" in parts:
        found = islice(found, int(parts["COUNT"]))
    for day, at in found:
        if after is None or day > after:
            yield day, at


def comes_at(day: date, at: time | None, zone: ZoneInfo) -> datetime:
    """
    The moment, in UTC, of a local time on a day: the day's start when it has no time.

    A time in a summer-time gap moves forward by the gap; a time that happens twice is the first (`fold=0`, which
    takes the offset in force before the change).
    """
    return datetime.combine(day, (at or time()).replace(fold=0), tzinfo=zone).astimezone(UTC)


def after_done(done_on: date, every: int, unit: Unit) -> date:
    """The next date of a series repeating some time after it was last done: a month end clamps to the last day."""
    match unit:
        case Unit.DAYS:
            delta = relativedelta(days=every)
        case Unit.WEEKS:
            delta = relativedelta(weeks=every)
        case Unit.MONTHS:
            delta = relativedelta(months=every)
        case Unit.YEARS:
            delta = relativedelta(years=every)
    return done_on + delta
