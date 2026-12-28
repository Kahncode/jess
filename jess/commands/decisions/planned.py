"""What the Inbox shows beside a card about the plan (`jess.commands.decisions.beside`)."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class _Beside(BaseModel):
    model_config = ConfigDict(frozen=True)


class ComesAfter(_Beside):
    title: str
    # None: it has no time yet
    starts_at: datetime | None


class DayLeft(_Beside):
    day: date
    # What is free within the task's hours
    free_minutes: int
    # You are off that day
    away: bool


class NoFitBeside(_Beside):
    """A task that doesn't fit before its due date: the task, and what each day until then has left."""

    kind: Literal["no_fit"] = "no_fit"
    item_id: UUID
    due: date
    # What has no time yet
    minutes: int
    after: list[ComesAfter]
    # The project it is in; None: on its own
    project: str | None
    days: list[DayLeft]
    # When it would be, against one rule; None: no exception makes it fit
    exception_at: datetime | None
    # The windows that rule keeps it in, when it is one on hours
    outside: list[str]


class MoveBeside(_Beside):
    item_id: UUID
    title: str
    # None: it has no time yet
    was_starts_at: datetime | None
    # None: no other time is free this week
    now_starts_at: datetime | None


class MovesBeside(_Beside):
    """Other times for what is planned: each thing that moves, and those that have nowhere else to go."""

    kind: Literal["moves"] = "moves"
    # The task they make room for, or that it is about; None: several
    item_id: UUID | None
    due: date | None
    moves: list[MoveBeside]


class PassedBeside(_Beside):
    starts_at: datetime
    # Something in your calendar was there, so it doesn't count
    event_there: bool


class PutOffBeside(_Beside):
    """The times a task had, each passed without it being done, since it was last worked on."""

    kind: Literal["put_off"] = "put_off"
    item_id: UUID
    times: list[PassedBeside]
