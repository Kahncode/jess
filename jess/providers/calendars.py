"""The interface for calendars: what any provider gives, in Jess's own types."""

from enum import StrEnum
from typing import Annotated, Protocol

from pydantic import BaseModel, ConfigDict, StringConstraints

from jess.providers.events import ID_LENGTH, Period, ReadEvents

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
