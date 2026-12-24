"""Writing in a fake Google's calendars: versions, `If-Match`, deleted events that can come back, and new calendars."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import unquote

import httpx2

from tests.fake_calendar import ME, FakeCalendars

_API = "https://www.googleapis.com/calendar/v3"
_ONE = re.compile(rf"{re.escape(_API)}/calendars/([^/]+)/events(?:/([^/]+))?")
_ENTRY = re.compile(rf"{re.escape(_API)}/users/me/calendarList/([^/]+)")


def entry(calendar_id: str, name: str, description: str = "", role: str = "owner") -> dict[str, Any]:
    """A calendar in the account's list."""
    color = {"backgroundColor": "#b5704f"}
    return {"id": calendar_id, "summary": name, "description": description, "accessRole": role} | color


@dataclass
class FakeWrites:
    events: FakeCalendars
    # The account's calendars beside the recorded ones, by id
    calendars: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Deleted events, as Google keeps them
    deleted: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)
    # Every write that reached Google, refused ones included
    writes: list[httpx2.Request] = field(default_factory=list)
    # Runs before a write is made, with its number from 1: an answer it gives, or raises, comes instead
    before: Callable[[int], httpx2.Response | None] = lambda _: None
    # Runs once it was made: raise, and the write is made but its answer lost
    after: Callable[[int], None] = lambda _: None
    _version: int = 0

    def answer(self, request: httpx2.Request) -> httpx2.Response | None:
        """None: not one of these requests."""
        address = str(request.url.copy_with(query=None))
        if (listed := _ENTRY.fullmatch(address)) is not None:
            found = self.calendars.get(unquote(listed[1]))
            return httpx2.Response(200, json=found) if found else _refused(404)
        one = _ONE.fullmatch(address)
        if request.method == "GET":
            return self._read(_calendar(one[1]), one[2]) if one is not None and one[2] else None
        self.writes.append(request)
        number = len(self.writes)
        if (instead := self.before(number)) is not None:
            return instead
        if one is not None:
            made = self._write(request, _calendar(one[1]), one[2])
        else:
            assert (request.method, address) == ("POST", f"{_API}/calendars")
            made = self._make(json.loads(request.content))
        self.after(number)
        return made

    def edit(self, calendar: str, event_id: str, **values: Any) -> None:  # noqa: ANN401
        """You change an event at Google."""
        self._save(calendar, self.events.kept[calendar][event_id] | values)

    def remove(self, calendar: str, event_id: str) -> None:
        kept = self.events.kept[calendar][event_id]
        self.events.delete(calendar, event_id)
        self._version += 1
        self.deleted[calendar, event_id] = kept | {"status": "cancelled", "etag": f'"v{self._version}"'}

    def _make(self, asked: dict[str, Any]) -> httpx2.Response:
        calendar_id = f"made{len(self.calendars) + 1}@group.calendar.google.com"
        self.calendars[calendar_id] = entry(calendar_id, asked["summary"], asked["description"])
        return httpx2.Response(200, json={"id": calendar_id} | asked)

    def _read(self, calendar: str, event_id: str) -> httpx2.Response:
        found = self._kept(calendar, event_id)
        return httpx2.Response(200, json=found) if found else _refused(404)

    def _kept(self, calendar: str, event_id: str) -> dict[str, Any] | None:
        return self.events.kept.get(calendar, {}).get(event_id) or self.deleted.get((calendar, event_id))

    def _write(self, request: httpx2.Request, calendar: str, event_id: str | None) -> httpx2.Response:
        # Its default is to email the guests
        assert dict(request.url.params) == {"sendUpdates": "none"}
        if event_id is None:
            new = json.loads(request.content)
            if self._kept(calendar, new["id"]):
                return _refused(409)
            you = {"email": ME}
            about = {"status": "confirmed", "creator": you, "organizer": you, "iCalUID": f"{new['id']}@google.com"}
            return self._save(calendar, about | new)
        if (kept := self._kept(calendar, event_id)) is None:
            return _refused(404)
        if request.headers["if-match"] != kept["etag"]:
            return _refused(412)
        if request.method == "DELETE":
            self.remove(calendar, event_id)
            return httpx2.Response(204)
        changed = json.loads(request.content)
        for when in ("start", "end"):
            changed[when] = {name: value for name, value in changed[when].items() if value is not None}
        if (properties := changed.get("extendedProperties")) is not None:
            # Merged one by one, and removed by a null
            private = kept.get("extendedProperties", {}).get("private", {}) | properties["private"]
            private = {name: value for name, value in private.items() if value is not None}
            changed["extendedProperties"] = {"private": private}
        self.deleted.pop((calendar, event_id), None)
        return self._save(calendar, kept | changed)

    def _save(self, calendar: str, event: dict[str, Any]) -> httpx2.Response:
        self._version += 1
        event |= {"etag": f'"v{self._version}"'}
        self.events.put(calendar, event)
        return httpx2.Response(200, json=event)


def _calendar(segment: str) -> str:
    return ME if segment == "primary" else unquote(segment)


def _refused(status: int) -> httpx2.Response:
    return httpx2.Response(status, json={"error": {"code": status}})
