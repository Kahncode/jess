"""The events a test puts in the fake Google's calendars, what a calendar answers instead, and the reads it saw."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from http import HTTPStatus
from typing import TYPE_CHECKING, Any

import httpx2

if TYPE_CHECKING:
    # The fake Google imports this module
    from tests.fake_google.accounts import Account

ME = "alex.example@gmail.com"
SAM = "sam@example.org"
_EVENTS = re.compile(r"/calendar/v3/calendars/([^/]+)/events")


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
    """The events of every account that has the calendar, as when it is shared between them."""

    accounts: Mapping[str, Account]
    # What a calendar answers instead: a status, with its headers
    refuses: dict[str, tuple[int, dict[str, str]]] = field(default_factory=dict)
    # Each read that worked, once at its last page: its calendar, and the token it came with
    reads: list[tuple[str, str | None]] = field(default_factory=list)

    def put(self, calendar: str, *events: dict[str, Any]) -> None:
        for account in self._having(calendar):
            for each in events:
                account.put_event(calendar, each["id"], each)

    def kept(self, calendar: str) -> dict[str, dict[str, Any]]:
        """The events there now, by id, without the deleted ones."""
        events = self._having(calendar)[0].events(calendar).all()
        return {each["id"]: each for each in events if each["status"] != "cancelled"}

    def delete(self, calendar: str, event_id: str) -> None:
        """An event, or a whole series."""
        for account in self._having(calendar):
            account.delete_event(calendar, event_id)

    def forget_tokens(self) -> None:
        for account in self.accounts.values():
            account.expire_sync_tokens()

    def refusal(self, request: httpx2.Request) -> httpx2.Response | None:
        calendar = _calendar_read(request)
        if calendar not in self.refuses:
            return None
        status, headers = self.refuses[calendar]
        return httpx2.Response(status, headers=headers, json={"error": {"code": status}})

    def note(self, request: httpx2.Request, answered: httpx2.Response) -> None:
        calendar = _calendar_read(request)
        if calendar and answered.status_code == HTTPStatus.OK and "nextSyncToken" in answered.json():
            self.reads.append((calendar, request.url.params.get("syncToken")))

    def _having(self, calendar: str) -> list[Account]:
        having = [account for account in self.accounts.values() if account.calendars.get(calendar)]
        assert having, f"No account has signed in with the calendar {calendar}"
        return having


def _calendar_read(request: httpx2.Request) -> str | None:
    """The calendar whose events this asks for."""
    found = _EVENTS.fullmatch(request.url.path) if request.method == "GET" else None
    return found[1] if found else None
