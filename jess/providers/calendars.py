"""The interface for calendars: what any provider gives, in Jess's own types."""

from collections.abc import Sequence
from enum import StrEnum
from typing import Annotated, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

from jess.providers.events import ID_LENGTH, Period, ReadEvents
from jess.providers.writing import CalendarRef, EventContent, KeptEvent
from shared.calendar_contract import EventChange

NAME_LENGTH = 200


class Role(StrEnum):
    """What the account may do with a calendar. Stored: never rename one."""

    OWNER = "owner"
    WRITER = "writer"
    READER = "reader"
    # When it is busy, not with what
    FREE_BUSY = "free_busy"


class Calendar(BaseModel):
    model_config = ConfigDict(frozen=True)

    # The provider's id of it
    external_id: Annotated[str, StringConstraints(min_length=1, max_length=ID_LENGTH)]
    name: Annotated[str, StringConstraints(min_length=1, max_length=NAME_LENGTH)]
    # As you set it there: `#0b8043`
    color: Annotated[str, StringConstraints(pattern=r"^#[0-9a-f]{6}$")] | None
    role: Role
    # The account's own
    main: bool
    # The Jess whose own calendar it is, by the mark in its description. Anyone who may rename it may have put it there
    instance: UUID | None = None


class AccountCalendars(BaseModel):
    """Every calendar an account sees, and the address people know it by, None when the provider didn't say."""

    model_config = ConfigDict(frozen=True)

    address: str | None
    calendars: tuple[Calendar, ...]


class CalendarProvider(Protocol):
    async def list_calendars(self) -> AccountCalendars:
        """Every calendar, hidden ones included, one main at most. Raises a `ProviderError`, never part of a list."""
        ...

    async def read_events(self, calendar_id: str, period: Period) -> ReadEvents:
        """Every event of a calendar that touches the period. Raises a `ProviderError`, never part of them."""
        ...

    async def read_changes(self, calendar_id: str, token: str) -> ReadEvents:
        """What changed since the read that gave the token, inside its period or not. Raises `TokenRefusedError` too."""
        ...

    async def make_jess_calendar(self, instance: UUID, zone: str) -> str:
        """A new calendar for this Jess, marked as its own, in this time zone. Its id."""
        ...

    async def read_event(self, calendar: CalendarRef, event_id: str) -> KeptEvent | None:
        """The event as it is now, a deleted one included. None: there never was one, or it is forgotten."""
        ...

    # `tell_guests`: the provider emails them; otherwise nobody. Each raises a `WriteError`: nothing was written; or a
    # `ProviderError`. After `UnreachableError` it may have been written all the same: only reading the event tells

    async def create_event(
        self,
        calendar: CalendarRef,
        event_id: str,
        content: EventContent,
        *,
        guests: Sequence[str] = (),
        out_of_office: bool = False,
    ) -> str:
        """
        A new event, under an id Jess chose (letters a to v and digits). Its guests are emailed. Its version.

        `out_of_office`: of that kind, on the main calendar, at times. It declines no one. `WriteRefusedError` where the
        account has none.
        """
        ...

    async def change_event(self, calendar: CalendarRef, event_id: str, etag: str, content: EventContent) -> str:
        """Give the event this content, if this is still its version. A deleted one comes back. Its new version."""
        ...

    async def change_own_event(
        self, calendar: CalendarRef, event_id: str, etag: str, change: EventChange, *, tell_guests: bool
    ) -> str:
        """Change only this of an event of yours, if this is still its version. A guest who stays keeps their answer."""
        ...

    async def delete_event(self, calendar: CalendarRef, event_id: str, etag: str, *, tell_guests: bool = False) -> None:
        """Delete the event, if this is still its version."""
        ...
