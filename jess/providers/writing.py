"""Writing events (tech §5.1), in Jess's own types: what an event of Jess's says, and why a write didn't happen."""

from dataclasses import dataclass
from datetime import date
from typing import Annotated, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, StringConstraints, model_validator

from jess.providers.events import DESCRIPTION_LENGTH, PLACE_LENGTH, TITLE_LENGTH
from shared.calendar_contract import MAIN, EventChange, EventTime

# Lines and tabs are the only control characters a provider keeps, so what is read back is what was written
_TEXT = r"^[^\x00-\x08\x0b-\x1f\x7f-\x9f]*$"


@dataclass(frozen=True)
class CalendarRef:
    """A calendar to write to. `main`: the account's own."""

    external_id: str
    main: bool

    @property
    def name(self) -> str:
        """As a request names it, and an effect's target."""
        return MAIN if self.main else self.external_id


class EventContent(BaseModel):
    """All that Jess writes of an event: at times, to the second, or on whole days (`ends_on`, the day after the last)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    # The item it is for, in a private property. None for one you made yourself in the Jess calendar
    item_id: UUID | None
    title: Annotated[str, StringConstraints(max_length=TITLE_LENGTH, pattern=_TEXT)] = ""
    description: Annotated[str, StringConstraints(max_length=DESCRIPTION_LENGTH, pattern=_TEXT)] = ""
    place: Annotated[str, StringConstraints(max_length=PLACE_LENGTH, pattern=_TEXT)] = ""
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    starts_on: date | None = None
    ends_on: date | None = None
    busy: bool = True

    @model_validator(mode="after")
    def _when(self) -> Self:
        timed = self.starts_at is not None and self.ends_at is not None and self.starts_on is self.ends_on is None
        days = self.starts_on is not None and self.ends_on is not None and self.starts_at is self.ends_at is None
        if not timed and not days:
            msg = "An event is at times or on whole days"
            raise ValueError(msg)
        if any(at is not None and at.microsecond for at in (self.starts_at, self.ends_at)):
            msg = "An event's times are whole seconds"
            raise ValueError(msg)
        return self


class KeptEvent(BaseModel):
    """An event as the provider has it now."""

    model_config = ConfigDict(frozen=True)

    # Its version: another one after any change
    etag: str
    # It is kept a while, and can be brought back
    deleted: bool
    # None when the provider no longer says it, or says more than Jess could write
    content: EventContent | None
    # You run it, on the calendar it was read in
    yours: bool = False
    made_by_jess: bool = False
    # Whom else it invites, by address. None: the provider didn't name them all
    guests: tuple[str, ...] | None = ()
    # By address, as the provider has them: anyone may have written them
    guest_names: dict[str, str] = {}
    # A whole series, by its first date
    repeats: bool = False
    # Of a series: its times follow this time zone's clocks
    zone: str | None = None


def change_to(kept: EventContent | None, to: EventContent | None, *, brings_back: bool = False) -> EventChange:
    """Only what differs, so that whatever else the event says stays as the provider has it."""
    if to is None:
        return EventChange(deletes=True)
    same = kept is not None and _times(kept) == _times(to)
    starts, ends = (None, None) if same else _times(to)
    return EventChange(
        title=to.title if kept is None or kept.title != to.title else None,
        description=to.description if kept is None or kept.description != to.description else None,
        place=to.place if kept is None or kept.place != to.place else None,
        starts=starts,
        ends=ends,
        busy=to.busy if kept is None or kept.busy != to.busy else None,
        brings_back=brings_back,
    )


def _times(content: EventContent) -> tuple[EventTime, EventTime]:
    return (
        EventTime(at=content.starts_at, on=content.starts_on),
        EventTime(at=content.ends_at, on=content.ends_on),
    )


class WriteError(Exception):
    """The provider, or the broker, refused a write: nothing was written."""


class EventChangedError(WriteError):
    """It isn't the version the write was for: changed, deleted, or already there."""


class WriteRefusedError(WriteError):
    """The broker's rules don't let Jess write there (`jess_secrets.google.writes`), or the provider won't have it."""


class NotAsWrittenError(WriteError):
    """Read back, the event doesn't say what was written."""
