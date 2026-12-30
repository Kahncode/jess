"""
What a planning rule in the user's own words takes and gives (tech §3.6), as `library/planning.py` has it for scripts.

It goes beside the library in each check, and beside each rule that runs: it is always this release's, and no file of the
library. Pydantic and the standard library alone. Every time is a local one, where the user is, without a time zone.

    class Given(Week): ...
    class Answer(Times): ...

    def run(given: Given) -> Answer:
        fridays = [day for day in given.days if day.weekday() == 4]
        return Answer(refused=[between(day, time(12), time(18)) for day in fridays])
"""

from datetime import date, datetime, time, timedelta
from typing import Annotated, Self

from pydantic import BaseModel, Field, NaiveDatetime, model_validator

# More times than this in one answer isn't a rule
MOST_TIMES = 500


class Time(BaseModel):
    """From a local time to a later one, the end excluded."""

    starts: NaiveDatetime
    ends: NaiveDatetime

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        if self.starts >= self.ends:
            msg = "A time ends after it starts"
            raise ValueError(msg)
        return self


class Window(BaseModel):
    """One of the user's named windows, with its hours on the days planned."""

    name: str
    hours: list[Time]


class Event(Time):
    """What the calendars have. `away`: out of office, all of it."""

    title: str
    away: bool


class Task(BaseModel):
    """The one task the rule is asked about."""

    title: str
    # "deep", "quick", "call", "email", "errand", "admin" or "social"
    mode: str | None
    space: str
    # The titles of what it is under, from the nearest up
    projects: list[str]
    people: list[str]
    minutes: int | None
    due: date | None
    # "urgent", "high", "medium" or "low"
    priority: str | None
    splittable: bool


class Week(BaseModel):
    """What a rule is given. The same week and task always get the same answer: there is no other input."""

    # Each day planned, in order: whole weeks, one or more
    days: list[date]
    windows: list[Window]
    # In order, those that touch the days
    events: list[Event]
    task: Task


type Several = Annotated[list[Time], Field(max_length=MOST_TIMES)]


class Times(BaseModel):
    """What a rule says of the task. Nothing given: it says nothing of it."""

    # Only at these times. None: at any
    allowed: Several | None = None
    # Never at these
    refused: Several = []
    # Rather not at these, however strict the rule is
    penalised: Several = []


def between(day: date, starts: time, ends: time) -> Time:
    """These hours of a day. An end at 00:00 is the day's end."""
    last = day + timedelta(days=1) if ends == time(0) else day
    return Time(starts=datetime.combine(day, starts), ends=datetime.combine(last, ends))
