"""
What tells Jess's own calendar and events apart from yours (tech §5.1), read the same way by `jess` and by `secrets`.

`jess` writes these marks through the broker; `secrets` looks for them itself before it lets a write through.
"""

import re
from datetime import UTC, date
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, StringConstraints

from shared.secrets_contract import Connection, Data

# What a new one is called. You may rename it: the name alone never proves whose it is
JESS_CALENDAR_NAME = "Jess"
# In the private properties of each event Jess creates: its item's id
JESS_PROPERTY = "jess_item"
_MARKER = re.compile(r"\bjess-instance:([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})\b")


def marker_of(instance: UUID) -> str:
    """The mark in the calendar's description. An instance has one user, so the user's id is the instance's."""
    return f"jess-instance:{instance}"


def instance_in(description: str) -> UUID | None:
    """The instance whose mark a calendar's description holds, None without one."""
    found = _MARKER.search(description)
    return UUID(found[1]) if found else None


# How Google names the main calendar of whichever account asks
MAIN = "primary"


class OwnEventAction(StrEnum):
    """What Jess does to your own events, as an effect (tech §5.1, D119). Stored with your rules: never rename one."""

    CREATE = "calendar.create"
    MOVE = "calendar.move"
    CHANGE = "calendar.change"
    CANCEL = "calendar.cancel"
    # Being off: out of office where Google has it, else an event on whole days
    CREATE_TIME_OFF = "calendar.create_time_off"
    # Google emails the guests, so what you allow for these is apart
    MOVE_WITH_GUESTS = "calendar.move_with_guests"
    CHANGE_WITH_GUESTS = "calendar.change_with_guests"
    CANCEL_WITH_GUESTS = "calendar.cancel_with_guests"
    CREATE_WITH_GUESTS = "calendar.create_with_guests"
    ADD_GUESTS = "calendar.add_guests"
    REMOVE_GUESTS = "calendar.remove_guests"
    # Your undo, on its own grant: never by a rule, and never for an event with guests
    PUT_BACK = "calendar.put_back"


WITH_GUESTS = frozenset(
    {
        OwnEventAction.MOVE_WITH_GUESTS,
        OwnEventAction.CHANGE_WITH_GUESTS,
        OwnEventAction.CANCEL_WITH_GUESTS,
        OwnEventAction.CREATE_WITH_GUESTS,
        OwnEventAction.ADD_GUESTS,
        OwnEventAction.REMOVE_GUESTS,
    }
)


class EventTime(Data):
    """A moment, or a whole day."""

    at: AwareDatetime | None = None
    on: date | None = None


class EventChange(Data):
    """
    All that one write changes of an event of yours; None: left as it is.

    `jess` says it with the effect, and `secrets` reads it again from the request itself: the two must be the same.
    """

    title: str | None = None
    description: str | None = None
    place: str | None = None
    starts: EventTime | None = None
    ends: EventTime | None = None
    busy: bool | None = None
    # A new one that says you are out of office. Google declines no one for it
    out_of_office: bool = False
    brings_back: bool = False
    deletes: bool = False
    # By address, in lower case and in order. Whoever else is invited stays, as they answered
    adds_guests: tuple[str, ...] = ()
    removes_guests: tuple[str, ...] = ()


def event_target(calendar: str, event_id: str | None, starts: EventTime | None = None) -> str:
    """
    An event of yours as an effect's target. `calendar`: its id, or `MAIN`. A date of a series has an id of its own.

    A new one is named by when it starts: worded otherwise, it is still the one you said no to.
    """
    if event_id is not None:
        return f"{calendar}/{event_id}"
    at, on = (starts.at, starts.on) if starts else (None, None)
    return f"{calendar}/new/{at.astimezone(UTC).isoformat() if at else on}"


class UseCalendar(Data):
    """You said that this calendar is the Jess calendar: `secrets` checks that it could be, then lets Jess write there."""

    user: UUID
    connection: Connection
    # The sign-in's secret
    secret_id: UUID
    calendar_id: Annotated[str, StringConstraints(min_length=1, max_length=255)]
