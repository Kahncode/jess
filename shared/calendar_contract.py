"""
What tells Jess's own calendar and events apart from yours (tech §5.1), read the same way by `jess` and by `secrets`.

`jess` writes these marks through the broker; `secrets` looks for them itself before it lets a write through.
"""

import re
from typing import Annotated
from uuid import UUID

from pydantic import StringConstraints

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


class UseCalendar(Data):
    """You said that this calendar is the Jess calendar: `secrets` checks that it could be, then lets Jess write there."""

    user: UUID
    connection: Connection
    # The sign-in's secret
    secret_id: UUID
    calendar_id: Annotated[str, StringConstraints(min_length=1, max_length=255)]
