"""
What a goal's time box is (features §3): a year, a quarter, or anything else, by how long it is. And the quarters.

One that starts a little late is still a year: "in 2027", added mid-January. So is a year that starts in September.
"""

from datetime import date, timedelta

from sqlalchemy import ColumnElement

from jess.commands.items.common import OPEN_STATUSES, Preset
from jess.db.item_models import Item

_DAY = timedelta(days=1)
_YEAR, _QUARTER = (350, 380), (80, 100)
_MONTHS = 3


def _lasts(start: date | None, end: date | None, days: tuple[int, int]) -> bool:
    return start is not None and end is not None and days[0] <= (end - start).days + 1 <= days[1]


def is_year(start: date | None, end: date | None) -> bool:
    return _lasts(start, end, _YEAR)


def is_quarter(start: date | None, end: date | None) -> bool:
    return _lasts(start, end, _QUARTER)


def open_yearly_goal() -> ColumnElement[bool]:
    """`is_year` for the database, of a goal still to reach."""
    days = Item.time_box_end - Item.time_box_start + 1
    goal = Item.preset.in_((Preset.GOAL, Preset.OBJECTIVE)) & Item.status.in_(OPEN_STATUSES)
    return goal & (Item.state == "active") & days.between(*_YEAR)


def quarter_of(day: date) -> date:
    """The first day of its quarter."""
    return date(day.year, (day.month - 1) // _MONTHS * _MONTHS + 1, 1)


def next_quarter(start: date) -> date:
    return quarter_of(start + 100 * _DAY)


def last_day(quarter: date) -> date:
    return next_quarter(quarter) - _DAY


def nearest_quarter(day: date) -> date:
    """From the middle of a quarter on, the next one."""
    return quarter_of(day + 45 * _DAY)


def year_from(start: date) -> date:
    """The last day of the year that starts on this one."""
    try:
        return start.replace(year=start.year + 1) - _DAY
    except ValueError:  # the 29th of February
        return date(start.year + 1, 2, 28)
