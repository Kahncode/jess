"""
What a routine's first lines may say (tech §3.13): nothing that isn't in the rows. Code finds what it can tell.

A date or a time is in a marker, and is one of the rows'. Any other number is in their words, or counts them.
"""

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Self

from pydantic import BaseModel

from jess.commands.routines.kinds import PartRow
from jess.outside.markers import unmarked

_MARKER = re.compile(r"\{\{\s*(\w+)\s*:(.*?)\}\}", re.DOTALL)
_SYMBOLS = {"EUR": "€", "GBP": "£", "USD": "$"}
_THOUSANDS = 3
_NUMBER = re.compile(r"\d+(?:[.,:]\d+)*")
_TIME = re.compile(r"(\d{1,2}):(\d{2})")


class PartToWord(BaseModel):
    part: str
    rows: list[PartRow]


class RowsToWord(BaseModel):
    """What a model words. Every time is where you are, without its zone, as a marker takes it."""

    routine: str
    now: datetime
    parts: list[PartToWord]

    @property
    def text(self) -> str:
        """As the model reads it: what the app opens and undoes is nothing to it."""
        unsaid = {"untrusted", "link", "undo", "asks"}
        return self.model_dump_json(exclude_none=True, exclude={"parts": {"__all__": {"rows": {"__all__": unsaid}}}})

    @property
    def rows(self) -> list[PartRow]:
        return [row for part in self.parts for row in part.rows]


def made_up(said: str, told: RowsToWord) -> list[str]:
    """What of the lines no row says, as written."""
    facts = _Facts.of(told)
    wrong = [found[0] for found in _MARKER.finditer(said) if not facts.tell(found[1], found[2].strip())]
    # As "three of five": more than all the rows counts nothing
    counts = {Decimal(number) for number in range(len(told.rows) + 1)}
    bare = _NUMBER.findall(_MARKER.sub(" ", said))
    return wrong + [each for each in bare if not _values(each) & (facts.numbers | counts)]


@dataclass(frozen=True)
class _Facts:
    text: str
    numbers: frozenset[Decimal | str]
    times: frozenset[datetime]
    days: frozenset[date]

    @classmethod
    def of(cls, told: RowsToWord) -> Self:
        rows = told.rows
        times = {each.replace(second=0, microsecond=0) for row in rows for each in (row.at, row.ends_at) if each}
        days = {day for row in rows for day in (row.on, row.due, *row.days) if day}
        # Without the marks, whose ids hold digits
        text = "\n".join(unmarked(each) for row in rows for each in (row.text, row.note) if each)
        return cls(
            text=text,
            numbers=frozenset(value for each in _NUMBER.findall(text) for value in _values(each)),
            times=frozenset(times),
            days=frozenset({told.now.date(), *(each.date() for each in times), *days}),
        )

    def tell(self, kind: str, value: str) -> bool:
        if kind == "date":
            return date.fromisoformat(value) in self.days
        if kind == "time":
            at = datetime.fromisoformat(value)
            if at.tzinfo is not None:
                return False  # the rows have none: the app would show another hour
            return at in self.times or (at.date() in self.days and bool(_values(f"{at:%H:%M}") & self.numbers))
        number, _, currency = value.partition(" ")
        symbol = _SYMBOLS.get(currency)
        return bool(_values(number) & self.numbers) and (symbol is None or symbol in self.text or currency in self.text)


def _values(number: str) -> set[Decimal | str]:
    """What the number may be, as people write it: "1,470" is a thousand or more, or one and a half."""
    if time := _TIME.fullmatch(number):
        return {f"{int(time[1])}:{time[2]}"}
    if ":" in number:
        return {number}  # an address and its port, a verse: as written, since anyone may have written it
    whole, separator, last = re.sub(r"[.,](?=.*[.,])", "", number).replace(",", ".").partition(".")
    values: set[Decimal | str] = {Decimal(f"{whole}{separator}{last}")}
    return values | {Decimal(whole + last)} if len(last) == _THOUSANDS else values
