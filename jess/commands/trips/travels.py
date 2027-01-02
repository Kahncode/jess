"""
What the events of a trip say of it: from when to when you are away, and whether that is a trip at all. Pure.

A trip starts when you set off and ends when you are back: with the way there and the way back, or with the stay when
there is none. It has at least one night away, in whatever time zone.
"""

from collections.abc import Iterable, Sequence
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from typing import Self
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict

from jess.commands.calendars.days import times_of
from jess.db.calendar_models import CalendarEventRow
from jess.db.trip_models import TripEvent

_DAY = timedelta(days=1)
# Away from before midnight until then, it is a night
_NIGHT_ENDS = time(4)
# A zone may keep another's time in winter alone
_HALF_A_YEAR = timedelta(days=182)


class Part(StrEnum):
    """What an event is of a trip. Stored: never rename one."""

    GOES = "goes"
    STAYS = "stays"
    RETURNS = "returns"


class PartOfTrip(BaseModel):
    """An event of a trip, and when it is."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    event_id: UUID
    calendar_id: UUID
    part: Part
    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @classmethod
    def of(cls, event: CalendarEventRow, part: Part, zone: ZoneInfo) -> Self:
        """`zone`: where its whole days are, the trip's."""
        starts_at, ends_at = times_of(event, zone)
        return cls(event_id=event.id, calendar_id=event.calendar_id, part=part, starts_at=starts_at, ends_at=ends_at)

    @classmethod
    def kept(cls, row: TripEvent) -> Self:
        return cls(
            event_id=row.event_id,
            calendar_id=row.calendar_id,
            part=Part(row.part),
            starts_at=row.starts_at,
            ends_at=row.ends_at,
        )


class Away(BaseModel):
    """From when to when you are away."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    starts_at: AwareDatetime
    ends_at: AwareDatetime


def away(parts: Iterable[PartOfTrip]) -> Away | None:
    """None when they don't say when you leave, or when you are back: a flight one way, and nowhere to stay."""
    of = {part: [each for each in parts if each.part is part] for part in Part}
    first, last = of[Part.GOES] or of[Part.STAYS], of[Part.RETURNS] or of[Part.STAYS]
    if not first or not last:
        return None
    starts_at, ends_at = min(each.starts_at for each in first), max(each.ends_at for each in last)
    return Away(starts_at=starts_at, ends_at=ends_at) if starts_at < ends_at else None


def has_a_night(when: Away, zone: ZoneInfo) -> bool:
    """Whether you are away all through a night there: a flight that lands after midnight is no night."""
    day = when.starts_at.astimezone(zone).date() + _DAY
    return datetime.combine(day, _NIGHT_ENDS, zone) <= when.ends_at


def days_away(when: Away, parts: Sequence[PartOfTrip], home: ZoneInfo, there: ZoneInfo) -> tuple[date, date]:
    """Its first and its last day: of the way there and back, at home; of the stay alone, there."""
    has = {each.part for each in parts}
    first = when.starts_at.astimezone(home if Part.GOES in has else there).date()
    # Whole days end at the midnight after the last
    last = (when.ends_at - timedelta(microseconds=1)).astimezone(home if Part.RETURNS in has else there).date()
    return first, last


def same_clock(one: ZoneInfo, other: ZoneInfo, now: datetime) -> bool:
    """Whether both say the same time, in summer and in winter: nothing then moves from one to the other."""
    return all(at.astimezone(one).utcoffset() == at.astimezone(other).utcoffset() for at in (now, now + _HALF_A_YEAR))
