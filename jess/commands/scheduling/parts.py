"""When an item can happen, in typed parts, never as a sentence: the app words it (features §7)."""

from datetime import datetime, time
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from jess.commands.items.common import Mode
from jess.commands.scheduling.hours import Hours
from jess.commands.scheduling.kinds import Strength
from jess.commands.scheduling.scope import ScopeView


class Side(StrEnum):
    """What says when an item can happen: your windows and days, then their hours."""

    WINDOWS = "windows"
    DAYS = "days"
    PLACE = "place"
    ITEM = "item"
    MODE = "mode"
    # Someone it needs to reach: `Unmet.people` says who
    PERSON = "person"


class _Part(BaseModel):
    model_config = ConfigDict(frozen=True)


class NamedPerson(_Part):
    id: UUID
    name: str


class NamedWindow(_Part):
    id: UUID
    name: str


class WindowsPart(_Part):
    windows: tuple[NamedWindow, ...]
    # Where it comes from and how strict it is; None when nothing speaks for the item: any of your windows
    said_by: ScopeView | None
    strength: Strength | None


class DaysPart(_Part):
    days: tuple[int, ...]
    said_by: ScopeView
    strength: Strength


class Above(_Part):
    """What it would have if it said nothing itself."""

    windows: WindowsPart
    days: DaysPart | None


class TheirHours(_Part):
    """The hours of the item's place, of itself, of its mode or of someone it needs to reach, in their time zone."""

    place_id: UUID | None
    item_id: UUID | None
    mode: Mode | None
    person: NamedPerson | None
    time_zone: str
    hours: Hours


class ReachedPerson(NamedPerson):
    """Someone, with when they can be reached, in their time zone."""

    time_zone: str
    hours: Hours


class UsualHours(_Part):
    """In your time zone, the same hours on each of these days (0 is Monday). An end at 00:00 is the day's end."""

    days: tuple[int, ...]
    starts: time
    ends: time


class Unmet(_Part):
    """
    The sides that don't meet in the period: `one` and `other`.

    `one` is empty when `other` has no time of its own then, and has several sides when they meet each other, but
    never at a time `other` has too.
    """

    one: tuple[Side, ...]
    other: Side
    # Those of the sides that are people: of two who are never free together, both
    people: tuple[ReachedPerson, ...] = ()


class FreeRange(_Part):
    starts_at: datetime
    ends_at: datetime


class CanHappen(_Part):
    # In the period, in order, never touching: empty when it can't happen then, and `unmet` says why
    ranges: tuple[FreeRange, ...]
    unmet: Unmet | None
    windows: WindowsPart
    # None: on any day
    days: DaysPart | None
    above: Above
    theirs: tuple[TheirHours, ...]
    # The week the period starts in, without the exceptions on dates: "weekdays, 09:00 to 16:00"
    usual: tuple[UsualHours, ...]
