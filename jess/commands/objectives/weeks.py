"""
Which week a day is in, in the user's formats (D49): the first day of the week, from the locale or the region override.

Weeks start on a Friday, Saturday, Sunday or Monday. Two weeks with different first days are the same one when they
share most of their days, which is when their first days are three days apart at most: so a choice stays in its week
when the formats change, and a device that has other formats than the settings still names the same week.
"""

from datetime import date, timedelta
from typing import Annotated

from pydantic import AfterValidator, Field
from sqlalchemy import ColumnElement
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.settings import read_settings
from jess.db.models import WeekObjective

WEEK = timedelta(days=7)
_NEAR = timedelta(days=3)
_MONDAY, _FRIDAY, _SATURDAY, _SUNDAY = 0, 4, 5, 6

# Unicode's CLDR 48, as browsers have it (`Intl.Locale.getWeekInfo`): every other region starts on Monday
_REGIONS = {
    _FRIDAY: "MV",
    _SATURDAY: "AF BH DJ DZ EG IQ IR JO KW LY OM QA SD SY",
    _SUNDAY: (
        "AG AS BD BR BS BT BW BZ CA CO DM DO ET GT GU HK HN ID IL IN IS JM JP KE KH KR LA MH MM MO MT MX MZ NI NP PA"
        " PE PH PK PR PT PY SA SG SV TH TT TW UM US VE VI WS YE ZA ZW"
    ),
}
# A language without a region, by the region it is most used in
_LANGUAGES = {
    _FRIDAY: "dv",
    _SATURDAY: "ar fa ps",
    _SUNDAY: (
        "af am as bn dz en gn gu he hi id is ja jv km kn ko ks lo ml mr mt my nd ne om or pa pt qu sd sm sn st su ta"
        " te th ti tl tn ts ur ve xh zu"
    ),
}
_BY_REGION = {region: day for day, regions in _REGIONS.items() for region in regions.split()}
_BY_LANGUAGE = {language: day for day, languages in _LANGUAGES.items() for language in languages.split()}


def _is_first_day(day: date) -> date:
    if day.weekday() not in {_MONDAY, _FRIDAY, _SATURDAY, _SUNDAY}:
        msg = "A week starts on a Friday, Saturday, Sunday or Monday"
        raise ValueError(msg)
    return day


# A week, by its first day. The bounds keep every day around it a date
Week = Annotated[date, Field(gt=date(2001, 1, 1), lt=date(2200, 1, 1)), AfterValidator(_is_first_day)]


def first_weekday(locale: str | None, region_override: str | None) -> int:
    """The weekday weeks start on, 0 for Monday, which it is while no locale is known."""
    language, *subtags = (locale or "").split("-")
    region = region_override
    for subtag in subtags:
        if region is not None or len(subtag) == 1:  # from a single letter on, extensions: `en-GB-u-hc-h12`
            break
        if len(subtag) == 2:  # noqa: PLR2004 - a region is two letters
            region = subtag.upper()
    if region is not None:
        return _BY_REGION.get(region, _MONDAY)
    return _BY_LANGUAGE.get(language.lower(), _MONDAY)


async def in_formats(session: AsyncSession, week: date) -> date:
    """The first day of this week in the user's formats, whichever day it was given to start on."""
    settings = await read_settings(session)
    middle = week + _NEAR
    return middle - timedelta(days=(middle.weekday() - first_weekday(settings.locale, settings.region_override)) % 7)


def same_week(week: date) -> ColumnElement[bool]:
    """The choices for this week, whichever day it started on when they were made."""
    return WeekObjective.week.between(week - _NEAR, week + _NEAR)


def earlier_week(week: date) -> ColumnElement[bool]:
    return WeekObjective.week < week - _NEAR
