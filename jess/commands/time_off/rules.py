"""
What may still happen during time off, as typed rules (tech §3.11): all code ever acts on, made from your words.

Stored in `time_off.rules`: never rename a field or a value.
"""

from datetime import time
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from jess.commands.items.common import Mode
from jess.db.notification_models import NotificationKind

type Minutes = Annotated[int, Field(ge=5, le=24 * 60)]
# Of each: all of them fit on the card that asks for your yes, so none is agreed to unseen
_MOST, _NAMED = 4, 5


class _Part(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class DailyHours(_Part):
    """The same local hours on some days of the week, every day without any. An end at 00:00 is the day's end."""

    starts: time
    ends: time
    # Monday is 0
    days: tuple[Annotated[int, Field(ge=0, le=6)], ...] = ()

    @model_validator(mode="after")
    def _forward(self) -> Self:
        if self.ends != time() and self.ends <= self.starts:
            msg = "The hours end after they start"
            raise ValueError(msg)
        return self


class AllowedWindow(DailyHours):
    """When something may be planned all the same, and how much."""

    longest_task: Minutes | None = None
    # Any without one
    modes: tuple[Mode, ...] = ()
    minutes_a_day: Minutes | None = None


class ExceptionKind(_Part):
    """What may ask to be planned in the blocked time. Each time, only your yes allows it."""

    words: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    urgent_only: bool = True
    modes: tuple[Mode, ...] = ()


class RoutineRules(_Part):
    """Those you named. The others follow what each one brings you."""

    paused: Annotated[tuple[UUID, ...], Field(max_length=_NAMED)] = ()
    running: Annotated[tuple[UUID, ...], Field(max_length=_NAMED)] = ()

    @model_validator(mode="after")
    def _one_way(self) -> Self:
        if set(self.paused) & set(self.running):
            msg = "A routine is paused or goes on, not both"
            raise ValueError(msg)
        return self


class TimeOffRules(_Part):
    # Never anything then
    blocked: Annotated[tuple[DailyHours, ...], Field(max_length=_MOST)] = ()
    # Nothing is planned outside these
    allowed: Annotated[tuple[AllowedWindow, ...], Field(max_length=_MOST)] = ()
    exceptions: Annotated[tuple[ExceptionKind, ...], Field(max_length=_MOST)] = ()
    routines: RoutineRules = RoutineRules()
    # What about the space may reach you
    notifications: tuple[NotificationKind, ...] = (NotificationKind.FAILURE, NotificationKind.ASKED)
