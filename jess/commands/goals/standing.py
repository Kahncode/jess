"""
How a goal is going (features §3, At risk): where it is, beside a straight line from its start to its target date.

Values and days alone. The same line serves a number that goes down, such as a weight or a debt: what counts is the
part of the way from the start to the target.
"""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from fractions import Fraction


class Going(StrEnum):
    ON_TRACK = "on_track"
    BEHIND = "behind"
    REACHED = "reached"
    # It has no date to be reached by, or nothing says where it is
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Line:
    start: Fraction
    # Never the start
    target: Fraction
    starts_on: date
    # None: it has no date to be reached by
    ends_on: date | None

    def part_by(self, day: date) -> Fraction | None:
        """The part of the way it should have gone by then, from 0 to 1."""
        if self.ends_on is None:
            return None
        whole = (self.ends_on - self.starts_on).days
        if whole <= 0:
            return Fraction(int(day >= self.ends_on))
        return min(max(Fraction((day - self.starts_on).days, whole), Fraction(0)), Fraction(1))

    def should_be(self, day: date) -> Fraction | None:
        part = self.part_by(day)
        return None if part is None else self.start + part * (self.target - self.start)

    def going(self, value: Fraction | None, day: date) -> Going:
        if value is None:
            return Going.UNKNOWN
        gone = (value - self.start) / (self.target - self.start)
        if gone >= 1:
            return Going.REACHED
        if (part := self.part_by(day)) is None:
            return Going.UNKNOWN
        return Going.BEHIND if gone < part else Going.ON_TRACK
