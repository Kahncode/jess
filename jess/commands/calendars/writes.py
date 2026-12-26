"""The writes of a set, as code asks for them, and why a set wasn't made (tech §3.6)."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from jess.commands.connections.reading import ProblemView
from jess.commands.layer import CommandError
from jess.providers.problems import ProviderError
from jess.providers.writing import (
    CalendarRef,
    EventChangedError,
    EventContent,
    NotAsWrittenError,
    WriteError,
)


@dataclass(frozen=True)
class WritableCalendar:
    """A calendar Jess may write to, by the provider's ids: the Jess calendar, an account's main one, or another of yours."""

    account_id: str
    external_id: str
    main: bool
    # What is written there is an event of yours, not one of Jess's own
    yours: bool = False

    @property
    def ref(self) -> CalendarRef:
        return CalendarRef(self.external_id, self.main)


@dataclass(frozen=True)
class EventWrite:
    """
    What one event is to become: `content`, or deleted when it is None.

    `etag`: the version Jess read, for an event there is; the write is refused once it changed. None for a new event, or
    with `brings_back` for a deleted one.
    """

    calendar: WritableCalendar
    event_id: str
    content: EventContent | None
    etag: str | None = None
    brings_back: bool = False

    def __post_init__(self) -> None:
        if self.etag is None and self.content is None:
            msg = "A deletion names the version it is of"
            raise ValueError(msg)


def new_event_id() -> str:
    """An id Jess chooses, so an event whose write was cut short is found by it."""
    return uuid.uuid7().hex


class Left(StrEnum):
    """Why a write couldn't be taken back."""

    # You, or another app, changed the event meanwhile
    CHANGED = "changed"
    # The provider didn't say: Jess checks again until it does
    UNKNOWN = "unknown"


class LeftEvent(BaseModel):
    """A write of a set that failed, still there."""

    calendar_id: str
    event_id: str
    title: str
    # What the write did
    was: str
    why: Left


class Reason(StrEnum):
    # An event isn't as Jess read it
    CHANGED = "changed"
    # The broker's rules don't allow it
    REFUSED = "refused"
    # Read back, an event didn't say what was written
    NOT_AS_WRITTEN = "not_as_written"
    # The account has a problem: `problem` says which
    ACCOUNT = "account"
    # What was to be recorded with it was refused
    NOT_RECORDED = "not_recorded"


class CalendarWriteFailedError(CommandError):
    """
    A set of writes wasn't made (tech §3.6): nothing of it stays, but what `left` names.

    `event_id`: the event that stopped it, when one did.
    """

    code = "calendar_write_failed"

    def __init__(self, cause: Exception, event_id: str | None = None, left: Sequence[LeftEvent] = ()) -> None:
        super().__init__("Your calendar wasn't changed" if not left else "Only part of this could be taken back")
        self.reason = _reason(cause)
        self.problem = ProblemView.of(cause) if isinstance(cause, ProviderError) else None
        self.event_id = event_id
        self.left = tuple(left)

    def details(self) -> dict[str, Any]:
        return {
            "reason": self.reason.value,
            "problem": self.problem.model_dump(mode="json") if self.problem else None,
            "left": [each.model_dump(mode="json") for each in self.left],
        }


def _reason(cause: Exception) -> Reason:
    match cause:
        case ProviderError():
            return Reason.ACCOUNT
        case EventChangedError():
            return Reason.CHANGED
        case NotAsWrittenError():
            return Reason.NOT_AS_WRITTEN
        case WriteError():
            return Reason.REFUSED
        case _:
            return Reason.NOT_RECORDED


@dataclass(frozen=True)
class Noted:
    """A write of the journal: what the event said before, and is to say after."""

    id: UUID
    calendar: WritableCalendar
    event_id: str
    before: EventContent | None
    after: EventContent | None
    etag_before: str | None

    def left(self, why: Left) -> LeftEvent:
        was = "changed" if self.before and self.after else "added" if self.after else "deleted"
        title = (self.after or self.before or EventContent.model_construct(title="")).title
        return LeftEvent(calendar_id=self.calendar.external_id, event_id=self.event_id, title=title, was=was, why=why)
