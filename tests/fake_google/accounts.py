"""A Google account: its calendars with their events, its contacts, its mail and its Drive. What a test does to it is done "in Google"."""

from base64 import urlsafe_b64encode
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from tests.fake_google.answers import recording
from tests.fake_google.drive_api import FakeDrive
from tests.fake_google.mailbox import Mailbox
from tests.fake_google.synced import Item, Synced


class NoCalendarError(Exception):
    """The account has no calendar with this id."""


def recorded_calendars() -> list[Item]:
    """The calendars of the recorded account, over its two pages."""
    pages = (recording(f"calendars_page_{number}") for number in (1, 2))
    return [entry for page in pages for entry in page["response"]["body"]["items"]]


def _page(event_id: str, calendar_id: str) -> str:
    """The event's page in Google Calendar, whose address holds both ids."""
    ids = urlsafe_b64encode(f"{event_id} {calendar_id}".encode()).decode().rstrip("=")
    return f"https://www.google.com/calendar/event?eid={ids}"


def _seen_from(calendar_id: str, person: dict[str, Any]) -> dict[str, Any]:
    """Google says who is the calendar the event is read in."""
    return person | {"self": True} if person.get("email") == calendar_id else person


@dataclass
class Account:
    calendars: Synced = field(default_factory=Synced)
    contacts: Synced = field(default_factory=Synced)
    mail: Mailbox = field(default_factory=Mailbox)
    drive: FakeDrive = field(default_factory=FakeDrive)
    # A search finds them once an empty one had Google load them
    contacts_ready: bool = False
    # Of a company or a school: only these have out of office events
    for_work: bool = False
    # The calendars Jess made: `calendar.app.created` reaches no other
    made_by_app: set[str] = field(default_factory=set)
    _events: dict[str, Synced] = field(default_factory=dict)

    @classmethod
    def of(cls, calendars: list[Item]) -> Account:
        account = cls()
        for entry in calendars:
            account.calendars.put(entry["id"], entry)
        return account

    @property
    def address(self) -> str:
        """The account's address, its main calendar's id."""
        return next((entry["id"] for entry in self.calendars.all() if entry.get("primary")), "")

    def calendar(self, calendar_id: str) -> Item:
        entry = self.calendars.get(self.address if calendar_id == "primary" else calendar_id)
        if entry is None:
            raise NoCalendarError(calendar_id)
        return entry

    def events(self, calendar_id: str) -> Synced:
        return self._events.setdefault(self.calendar(calendar_id)["id"], Synced())

    def put_event(self, calendar_id: str, event_id: str, content: dict[str, Any]) -> Item:
        """Add or replace an event, with what Google fills in."""
        events, calendar = self.events(calendar_id), self.calendar(calendar_id)
        now = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        held = events.get(event_id) or {}
        given = {
            "kind": "calendar#event",
            "status": "confirmed",
            "eventType": "default",
            "htmlLink": _page(event_id, calendar["id"]),
            "organizer": {"email": calendar["id"], "self": True},
        }
        whole = given | content | {"id": event_id, "created": held.get("created", now), "updated": now}
        whole["organizer"] = _seen_from(calendar["id"], whole["organizer"])
        if "attendees" in whole:
            whole["attendees"] = [_seen_from(calendar["id"], each) for each in whole["attendees"]]
        return events.put(event_id, whole)

    def delete_event(self, calendar_id: str, event_id: str) -> None:
        """
        It stays in Google's list as cancelled, for who syncs, with what it said, so it can be put back.

        Of a whole series, Google may name the series alone.
        """
        events = self.events(calendar_id)
        for each in events.all():
            if each.get("recurringEventId") == event_id:
                events.drop(each["id"])
        events.put(
            event_id, (events.get(event_id) or {}) | {"kind": "calendar#event", "id": event_id, "status": "cancelled"}
        )

    def put_contact(self, contact_id: str, content: dict[str, Any]) -> None:
        self.contacts.put(contact_id, content | {"resourceName": f"people/{contact_id}"})

    def delete_contact(self, contact_id: str) -> None:
        self.contacts.put(contact_id, {"resourceName": f"people/{contact_id}", "metadata": {"deleted": True}})

    def expire_sync_tokens(self) -> None:
        """The next read from any sync token is refused, as when Google forgets one."""
        for synced in (self.calendars, self.contacts, *self._events.values()):
            synced.expire_tokens()
