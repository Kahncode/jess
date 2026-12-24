"""The writes that reach the fake Google: what a test sees of them, and what it makes happen before or after one."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx2

from tests.fake_calendar import FakeCalendars


def entry(calendar_id: str, name: str, description: str = "", role: str = "owner") -> dict[str, Any]:
    """A calendar in the account's list."""
    color = {"backgroundColor": "#b5704f"}
    return {"id": calendar_id, "summary": name, "description": description, "accessRole": role} | color


@dataclass
class FakeWrites:
    events: FakeCalendars
    # Every write that reached Google, refused ones included
    writes: list[httpx2.Request] = field(default_factory=list)
    # Runs before a write is made, with its number from 1: an answer it gives, or raises, comes instead
    before: Callable[[int], httpx2.Response | None] = lambda _: None
    # Runs once it was made: raise, and the write is made but its answer lost
    after: Callable[[int], None] = lambda _: None

    def through(self, request: httpx2.Request, write: Callable[[], httpx2.Response]) -> httpx2.Response:
        self.writes.append(request)
        number = len(self.writes)
        if (instead := self.before(number)) is not None:
            return instead
        made = write()
        self.after(number)
        return made

    def edit(self, calendar: str, event_id: str, **values: Any) -> None:  # noqa: ANN401
        """You change an event at Google."""
        self.events.put(calendar, self.events.kept(calendar)[event_id] | values)

    def remove(self, calendar: str, event_id: str) -> None:
        self.events.delete(calendar, event_id)
