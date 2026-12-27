"""An event of a calendar, in Jess's own types: a repeating one is given as its single dates."""

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, StringConstraints, model_validator

ID_LENGTH = 1024
TITLE_LENGTH = 1000
PLACE_LENGTH = 1000
DESCRIPTION_LENGTH = 8192
LINK_LENGTH = 2048

type _Id = Annotated[str, StringConstraints(min_length=1, max_length=ID_LENGTH)]


class EventStatus(StrEnum):
    """A cancelled event is a deleted one: it is never given. Stored: never rename one."""

    CONFIRMED = "confirmed"
    TENTATIVE = "tentative"


class Reply(StrEnum):
    """Your answer to an invitation. Stored: never rename one."""

    ACCEPTED = "accepted"
    TENTATIVE = "tentative"
    DECLINED = "declined"
    WAITING = "waiting"


class EventKind(StrEnum):
    """Stored: never rename one."""

    NORMAL = "normal"
    OUT_OF_OFFICE = "out_of_office"
    FOCUS_TIME = "focus_time"
    WORKING_LOCATION = "working_location"
    BIRTHDAY = "birthday"
    # Made by the provider from a mail: its text is the sender's, though the calendar's owner is its author
    FROM_MAIL = "from_mail"
    # One this release doesn't know
    OTHER = "other"


class Period(BaseModel):
    """From a moment to a later one, the end excluded."""

    model_config = ConfigDict(frozen=True)

    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        if self.starts_at >= self.ends_at:
            msg = "A period ends after it starts"
            raise ValueError(msg)
        return self


class CalendarEvent(BaseModel):
    """Either at times (`starts_at`, `ends_at`), or on whole days (`starts_on`, and `ends_on`, the day after the last)."""

    model_config = ConfigDict(frozen=True)

    # The provider's id of it, in its calendar
    external_id: _Id
    # The repeating event it is a date of
    series_id: _Id | None = None
    # The same meeting has the same one in every calendar, and so do all the dates of a repeating one
    uid: _Id | None = None
    title: str = ""
    description: str = ""
    place: str = ""
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    starts_on: date | None = None
    ends_on: date | None = None
    # Shown as busy there, not as free
    busy: bool
    status: EventStatus
    # None: you aren't invited, it is yours or only on a calendar you see
    reply: Reply | None = None
    kind: EventKind = EventKind.NORMAL
    etag: str
    made_by_jess: bool = False
    # Its page at the provider, at the provider's own address, None when it gave none
    link: Annotated[str, StringConstraints(max_length=LINK_LENGTH)] | None = None
    # The addresses of who created it and of who runs it, None when the provider doesn't say
    author: str | None = None
    organizer: str | None = None
    # The addresses of its other guests who didn't decline, without rooms
    guests: tuple[str, ...] = ()
    # Its guests may rewrite it
    guests_can_edit: bool = False


class ReadEvents(BaseModel):
    """A calendar's events, all pages of them, or what changed in them."""

    model_config = ConfigDict(frozen=True)

    events: tuple[CalendarEvent, ...]
    # The ids of those deleted, a whole repeating event's included. Always empty for a whole read
    removed: tuple[str, ...] = ()
    # What the next read of the changes starts from, None when the provider gave none: read it all again
    token: str | None


class TokenRefusedError(Exception):
    """The provider no longer knows this token: nothing is wrong, but the calendar is to be read whole."""
