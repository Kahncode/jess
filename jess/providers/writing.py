"""Writing events (tech §5.1), in Jess's own types: what an event of Jess's says, and why a write didn't happen."""

from dataclasses import dataclass
from datetime import date
from typing import Annotated, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, StringConstraints, model_validator

from jess.providers.events import DESCRIPTION_LENGTH, PLACE_LENGTH, TITLE_LENGTH

# Lines and tabs are the only control characters a provider keeps, so what is read back is what was written
_TEXT = r"^[^\x00-\x08\x0b-\x1f\x7f-\x9f]*$"


@dataclass(frozen=True)
class CalendarRef:
    """A calendar to write to. `main`: the account's own."""

    external_id: str
    main: bool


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


class WriteError(Exception):
    """The provider, or the broker, refused a write: nothing was written."""


class EventChangedError(WriteError):
    """It isn't the version the write was for: changed, deleted, or already there."""


class WriteRefusedError(WriteError):
    """The broker's rules don't let Jess write there (`jess_secrets.google.writes`)."""


class NotAsWrittenError(WriteError):
    """Read back, the event doesn't say what was written."""
