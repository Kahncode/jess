"""The events of a fake Google's calendars: read whole in a period or as changes since a token, in pages of two."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

import httpx2

ME = "alex.example@gmail.com"
_PAGE = 2


def event(event_id: str, start: str, end: str, **more: Any) -> dict[str, Any]:  # noqa: ANN401
    """One you wrote yourself, unless told otherwise: on whole days for `2027-01-04`, else at times."""
    name = "date" if len(start) == len("2027-01-04") else "dateTime"
    you = {"email": ME}
    body = {"id": event_id, "status": "confirmed", "etag": f'"{event_id}"', "iCalUID": f"{event_id}@google.com"}
    return (
        body
        | {"summary": event_id, "start": {name: start}, "end": {name: end}, "creator": you, "organizer": you}
        | more
    )


@dataclass
class FakeCalendars:
    kept: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)
    # What a calendar answers instead: a status, with its headers
    refuses: dict[str, tuple[int, dict[str, str]]] = field(default_factory=dict)
    # Tokens given before this number are too old
    forgotten: int = 0
    # Each read that worked: its calendar, and the token it came with
    reads: list[tuple[str, str | None]] = field(default_factory=list)
    _log: list[tuple[str, str]] = field(default_factory=list)

    def put(self, calendar: str, *events: dict[str, Any]) -> None:
        for each in events:
            self.kept.setdefault(calendar, {})[each["id"]] = each
            self._log.append((calendar, each["id"]))

    def delete(self, calendar: str, event_id: str) -> None:
        """An event, or a whole series: Google may then name the series alone."""
        kept = self.kept[calendar]
        for gone in [key for key, each in kept.items() if event_id in {key, each.get("recurringEventId")}]:
            del kept[gone]
        self._log.append((calendar, event_id))

    def forget_tokens(self) -> None:
        self._log.append(("", ""))
        self.forgotten = len(self._log)

    def answer(self, calendar: str, asked: Mapping[str, str]) -> httpx2.Response:
        if calendar in self.refuses:
            status, headers = self.refuses[calendar]
            return httpx2.Response(status, headers=headers, json={"error": {"code": status}})
        token = asked.get("syncToken")
        if token is not None:
            if int(token) < self.forgotten:
                return httpx2.Response(410, json={"error": {"errors": [{"reason": "fullSyncRequired"}]}})
            changed = dict.fromkeys(event_id for name, event_id in self._log[int(token) :] if name == calendar)
            gone = {"status": "cancelled"}
            items = [self.kept.get(calendar, {}).get(each, {"id": each} | gone) for each in changed]
        else:
            starts = datetime.fromisoformat(asked.get("timeMin", "1970-01-01T00:00:00Z"))
            ends = datetime.fromisoformat(asked.get("timeMax", "2100-01-01T00:00:00Z"))
            events = self.kept.get(calendar, {}).values()
            items = [each for each in events if _at(each["end"]) > starts and _at(each["start"]) < ends]
        first = int(asked.get("pageToken", 0))
        page: dict[str, Any] = {"items": items[first : first + _PAGE]}
        if first + _PAGE < len(items):
            return httpx2.Response(200, json=page | {"nextPageToken": str(first + _PAGE)})
        self.reads.append((calendar, token))
        return httpx2.Response(200, json=page | {"nextSyncToken": str(len(self._log))})


def _at(when: dict[str, str]) -> datetime:
    if "date" in when:
        return datetime.combine(date.fromisoformat(when["date"]), datetime.min.time(), UTC)
    return datetime.fromisoformat(when["dateTime"])
