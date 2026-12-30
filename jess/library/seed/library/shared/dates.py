"""Reads a date as people write it in English, French or Spanish, such as 3 mars 2026 or 03/03/26."""

import re
import unicodedata
from datetime import date

# By their first letters, without accents
_MONTHS = {
    1: ("jan", "ene"),
    2: ("feb", "fev"),
    3: ("mar",),
    4: ("apr", "avr", "abr"),
    5: ("may", "mai"),
    6: ("jun", "juin"),
    7: ("jul", "juil"),
    8: ("aug", "aou", "ago"),
    9: ("sep", "set"),
    10: ("oct",),
    11: ("nov",),
    12: ("dec", "dic"),
}
_YEAR_FIRST = re.compile(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[t ].*)?")
_NUMBERS = re.compile(r"(\d{1,2})[-/. ](\d{1,2})[-/. ](\d{4}|\d{2})")
_DAY_THEN_MONTH = re.compile(
    r"(\d{1,2})(?:st|nd|rd|th|er|\.)?[ -](?:of |de )?([a-z]{3,})\.?,?[ -](?:de |del )?(\d{4}|\d{2})"
)
_MONTH_THEN_DAY = re.compile(r"([a-z]{3,})\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})")
_WEEKDAY = re.compile(r"^[a-z]+\.?,? (?=(?:\d|[a-z]{3,}\.? \d))")


def read_date(text: str, *, month_first: bool = False) -> date:
    """Read one date with its year. In 03/04/26 the day is first, unless `month_first`, as Americans write."""
    plain = " ".join(_without_accents(text.lower()).split())
    for said in (plain, _WEEKDAY.sub("", plain)):
        if found := _YEAR_FIRST.fullmatch(said):
            year, month, day = (int(each) for each in found.groups())
            return date(year, month, day)
        if found := _NUMBERS.fullmatch(said):
            one, other, year = found.groups()
            day, month = (other, one) if month_first else (one, other)
            return date(_whole(year), int(month), int(day))
        if (found := _DAY_THEN_MONTH.fullmatch(said)) and (number := _month(found[2])):
            return date(_whole(found[3]), number, int(found[1]))
        if (found := _MONTH_THEN_DAY.fullmatch(said)) and (number := _month(found[1])):
            return date(int(found[3]), number, int(found[2]))
    msg = f"Not a date with its year: {text!r}"
    raise ValueError(msg)


def _without_accents(text: str) -> str:
    return "".join(each for each in unicodedata.normalize("NFD", text) if not unicodedata.combining(each))


def _month(name: str) -> int | None:
    return next((number for number, starts in _MONTHS.items() if name.startswith(starts)), None)


def _whole(year: str) -> int:
    """Read 26 as 2026."""
    return int(year) if len(year) > 2 else 2000 + int(year)  # noqa: PLR2004 - its digits
