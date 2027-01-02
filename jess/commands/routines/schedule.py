"""
When a routine runs (features §10, tech §3.13): it follows your hours, or a time and days you set, or starts on an event.

Pure: from your windows as they are, each time asked. A day without a window has no first window and no end of work, and
a week without one has no end: the routine then waits for the next that has.
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from jess.commands.conditions.specs import EventChanges, EventEnds, ItemStatusIs, ReplyArrives
from jess.commands.scheduling.hours import Hours, TimeOfDay
from jess.commands.scheduling.kinds import Days
from jess.commands.scheduling.spans import MIDNIGHT, Span
from jess.commands.series.rules import comes_at

BEFORE_THE_WEEK_ENDS = timedelta(hours=2)
_DAY = timedelta(days=1)
# How far ahead it looks for a day with a window, or a day of a month
_LOOKS_AHEAD = 400


class Follows(StrEnum):
    """Stored: never rename one."""

    # The start of the day's first window
    FIRST_WINDOW = "first_window"
    # The end of work, or of the last window of a day without work
    WORK_END = "work_end"
    # Two hours before the last work window of the week ends
    WORK_WEEK_END = "work_week_end"


class _Schedule(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# A name, a company, an address or its domain, or for a meeting words of its title
Who = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200, pattern=r"^[^\x00\r\n]*$")]


class FollowsHours(_Schedule):
    kind: Literal["follows_hours"] = "follows_hours"
    follows: Follows


class AtTime(_Schedule):
    """A time you set, on days of the week (0 is Monday), or on the first of them in each month."""

    kind: Literal["at_time"] = "at_time"
    at: TimeOfDay
    days: Days
    monthly: bool = False


class NewMail(_Schedule):
    """An email came: from anyone, or only from someone or from the people of a project."""

    on: Literal["new_mail"] = "new_mail"
    who: Who | None = None
    project_id: UUID | None = None


class FileAdded(_Schedule):
    """You added a file to Jess."""

    on: Literal["file_added"] = "file_added"


class MeetingEnded(_Schedule):
    """A meeting with other people ended: any, or only one of a calendar, with someone or with the people of a project."""

    on: Literal["meeting_ended"] = "meeting_ended"
    who: Who | None = None
    project_id: UUID | None = None
    calendar_id: UUID | None = None


class ConditionMet(_Schedule):
    """Something the user described came true, each time it does."""

    on: Literal["condition"] = "condition"
    condition: ItemStatusIs | EventEnds | EventChanges | ReplyArrives = Field(discriminator="kind")


type StartsOn = Annotated[NewMail | FileAdded | MeetingEnded | ConditionMet, Field(discriminator="on")]


class WhenHappens(_Schedule):
    """It starts when something happens. Several at once make one run."""

    kind: Literal["when_happens"] = "when_happens"
    event: StartsOn


type Schedule = Annotated[FollowsHours | AtTime | WhenHappens, Field(discriminator="kind")]


@dataclass(frozen=True)
class NamedHours:
    """A window's hours, in its time zone."""

    hours: Hours
    zone: ZoneInfo
    work: bool


@dataclass(frozen=True)
class YourHours:
    """Your windows now, and where you are."""

    zone: ZoneInfo
    windows: tuple[NamedHours, ...]
    # The day your weeks start on, 0 for Monday
    first_weekday: int = 0

    def on(self, day: date) -> list[tuple[Span, bool]]:
        """The windows that start on this day where you are, in order, and whether each is for work."""
        found = []
        for window in self.windows:
            # Its own day may be the one before or after yours
            for its_day in (day - _DAY, day, day + _DAY):
                for starts, ends in window.hours.on(its_day):
                    starts_at = comes_at(its_day, starts, window.zone)
                    ends_at = comes_at(its_day + _DAY if ends == MIDNIGHT else its_day, ends, window.zone)
                    if starts_at < ends_at and starts_at.astimezone(self.zone).date() == day:
                        found.append((Span(starts_at, ends_at), window.work))
        return sorted(found)

    def next_time(self, schedule: Schedule, after: datetime) -> datetime | None:
        """The first time after this moment. None: nothing in more than a year has one, or an event starts it."""
        if isinstance(schedule, WhenHappens):
            return None
        times = self._set_times(schedule, after) if isinstance(schedule, AtTime) else self._followed(schedule, after)
        return next((at for at in times if at > after), None)

    def once_per(self, schedule: Schedule, ran_at: datetime) -> datetime:
        """The end of the day, or of the week, that a run stands for: moved hours never bring a second one in it."""
        day = ran_at.astimezone(self.zone).date()
        weekly = isinstance(schedule, FollowsHours) and schedule.follows is Follows.WORK_WEEK_END
        last = self._first_day(day) + 6 * _DAY if weekly else day
        return comes_at(last + _DAY, None, self.zone) - timedelta(microseconds=1)

    def _first_day(self, day: date) -> date:
        """The first day of its week."""
        return day - (day.weekday() - self.first_weekday) % 7 * _DAY

    def _days(self, after: datetime) -> Iterator[date]:
        # From the day before: work that ends past midnight belongs to the day it started
        first = after.astimezone(self.zone).date() - _DAY
        return (first + number * _DAY for number in range(_LOOKS_AHEAD))

    def _set_times(self, schedule: AtTime, after: datetime) -> Iterator[datetime]:
        for day in self._days(after):
            if day.weekday() in schedule.days and not (schedule.monthly and _earlier_in_month(day, schedule.days)):
                yield comes_at(day, schedule.at, self.zone)

    def _followed(self, schedule: FollowsHours, after: datetime) -> Iterator[datetime]:
        if schedule.follows is Follows.WORK_WEEK_END:
            first = self._first_day(after.astimezone(self.zone).date()) - 7 * _DAY
            for week in range(_LOOKS_AHEAD // 7):
                days = [self.on(first + (7 * week + day) * _DAY) for day in range(7)]
                if (ends_at := _work_ends([each for day in days for each in day])) is not None:
                    yield ends_at - BEFORE_THE_WEEK_ENDS
            return
        for day in self._days(after):
            windows = self.on(day)
            if schedule.follows is Follows.FIRST_WINDOW and windows:
                yield windows[0][0].starts_at
            elif (ends_at := _work_ends(windows)) is not None:
                yield ends_at


def _work_ends(windows: Sequence[tuple[Span, bool]]) -> datetime | None:
    """When the last work window ends, or the last of any when none is for work."""
    work = [span.ends_at for span, is_work in windows if is_work]
    return max(work or [span.ends_at for span, _ in windows], default=None)


def _earlier_in_month(day: date, days: Days) -> bool:
    """Whether one of these days came earlier in its month."""
    return any((day - back * _DAY).weekday() in days for back in range(1, day.day))
