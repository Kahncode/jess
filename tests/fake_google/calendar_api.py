"""
The Calendar API of the fake Google: the calendar list, a calendar's events read and written, and a new calendar.

An event is what a test or Jess gave: a repeating one isn't expanded, so a test gives its times as events of their own,
with `recurringEventId`; the repeating event itself is left out where `singleEvents` asks for times.
"""

import json
import re
import uuid
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import unquote

import httpx2

from tests.fake_google.accounts import Account, NoCalendarError
from tests.fake_google.answers import answer, refused
from tests.fake_google.synced import Item, TokenRefusedError

_PREFIX = "/calendar/v3"
_LIST_PAGE, _EVENTS_PAGE = 2, 250
_EVENTS = re.compile(rf"{_PREFIX}/calendars/([^/]+)/events(?:/([^/]+))?")
# A sync token already says which events: Google refuses these beside one
_NOT_WITH_SYNC = {"timeMin", "timeMax", "updatedMin", "orderBy"}
LIST_READ, EVENTS_READ = "calendar.calendarlist.readonly", "calendar.events.readonly"
OWNED, MADE = "calendar.events.owned", "calendar.app.created"


def answer_calendar(request: httpx2.Request, account: Account, granted: set[str]) -> httpx2.Response:
    """`granted`: the permissions' last parts, such as `calendar.events.owned`."""
    path = request.url.raw_path.decode("ascii").partition("?")[0]
    try:
        if (request.method, path) == ("GET", f"{_PREFIX}/users/me/calendarList"):
            return _calendar_list(request, account) if LIST_READ in granted else answer("permission_missing")
        if (request.method, path) == ("POST", f"{_PREFIX}/calendars"):
            return _new_calendar(request, account) if MADE in granted else answer("permission_missing")
        if found := _EVENTS.fullmatch(path):
            event_id = found[2] and unquote(found[2])
            return _events(request, account, granted, unquote(found[1]), event_id)
    except TokenRefusedError:
        return refused(410, "fullSyncRequired", "Sync token is no longer valid, a full sync is required.")
    except NoCalendarError:
        pass
    return refused(404, "notFound", "Not Found")


def _calendar_list(request: httpx2.Request, account: Account) -> httpx2.Response:
    asked, calendars = request.url.params, account.calendars
    entries = calendars.since(asked["syncToken"]) if "syncToken" in asked else calendars.all()
    if asked.get("showHidden") != "true" and "syncToken" not in asked:
        entries = [entry for entry in entries if not entry.get("hidden")]
    # Pages as short as the recorded ones, whatever is asked: whoever reads one page only is caught
    page = calendars.page(entries, _LIST_PAGE, asked.get("pageToken"))
    return _listed("calendar#calendarList", page.items, page.next_page, page.next_sync)


def _listed(kind: str, items: list[Item], next_page: str | None, next_sync: str | None) -> httpx2.Response:
    tokens = {"nextPageToken": next_page} if next_page else {"nextSyncToken": next_sync}
    return httpx2.Response(200, json={"kind": kind, "items": items} | tokens)


def _new_calendar(request: httpx2.Request, account: Account) -> httpx2.Response:
    asked = json.loads(request.content)
    calendar_id = f"{uuid.uuid4().hex}@group.calendar.google.com"
    own = {"id": calendar_id, "summary": asked["summary"], "timeZone": asked.get("timeZone", "UTC")}
    account.calendars.put(calendar_id, own | {"kind": "calendar#calendarListEntry", "accessRole": "owner"})
    account.made_by_app.add(calendar_id)
    return httpx2.Response(200, json=own | {"kind": "calendar#calendar"})


def _events(
    request: httpx2.Request, account: Account, granted: set[str], calendar_id: str, event_id: str | None
) -> httpx2.Response:
    calendar = account.calendar(calendar_id)
    made, owner = calendar["id"] in account.made_by_app, calendar["accessRole"] == "owner"
    may_write = (made and MADE in granted) or (owner and OWNED in granted)
    if request.method == "GET":
        if not may_write and EVENTS_READ not in granted:
            return answer("permission_missing")
        return (
            _read_events(request, account, calendar_id)
            if event_id is None
            else _one(request, account, calendar_id, event_id)
        )
    if not granted & {OWNED, MADE}:
        return answer("permission_missing")
    if not may_write:
        return refused(403, "requiredAccessLevel", "You need to have writer access to this calendar.")
    if event_id is None:
        return _insert(request, account, calendar_id)
    return _change(request, account, calendar_id, event_id)


def _read_events(request: httpx2.Request, account: Account, calendar_id: str) -> httpx2.Response:
    asked, events = request.url.params, account.events(calendar_id)
    if "syncToken" in asked:
        if _NOT_WITH_SYNC & set(asked):
            return refused(400, "invalid", "Sync token cannot be used with other query restrictions.")
        found = events.since(asked["syncToken"])
    else:
        deleted = asked.get("showDeleted") == "true"
        found = [event for event in events.all() if deleted or event["status"] != "cancelled"]
        found = [event for event in found if event["status"] == "cancelled" or _within(event, asked)]
    if asked.get("singleEvents") == "true":
        found = [event for event in found if "recurrence" not in event]
        if asked.get("orderBy") == "startTime":
            found.sort(
                key=lambda event: _moment(event["start"]) if "start" in event else datetime.min.replace(tzinfo=UTC)
            )
    elif asked.get("orderBy") == "startTime":
        return refused(400, "invalid", "The requested ordering is not available for the particular query.")
    page = events.page(found, int(asked.get("maxResults", _EVENTS_PAGE)), asked.get("pageToken"))
    return _listed("calendar#events", page.items, page.next_page, page.next_sync)


def _within(event: Item, asked: httpx2.QueryParams) -> bool:
    after, before = asked.get("timeMin"), asked.get("timeMax")
    ends_after = not after or _moment(event["end"]) > datetime.fromisoformat(after)
    return ends_after and (not before or _moment(event["start"]) < datetime.fromisoformat(before))


def _moment(when: dict[str, str]) -> datetime:
    """An event's start or end; a whole day's, at midnight in UTC."""
    if "dateTime" in when:
        return datetime.fromisoformat(when["dateTime"])
    return datetime.combine(date.fromisoformat(when["date"]), datetime.min.time(), UTC)


def _one(request: httpx2.Request, account: Account, calendar_id: str, event_id: str) -> httpx2.Response:
    event = account.events(calendar_id).get(event_id)
    if event is None:
        return refused(404, "notFound", "Not Found")
    if request.headers.get("if-none-match") == event["etag"]:
        return httpx2.Response(304)
    return httpx2.Response(200, json=event)


def _insert(request: httpx2.Request, account: Account, calendar_id: str) -> httpx2.Response:
    asked: dict[str, Any] = json.loads(request.content)
    event_id = asked.get("id") or uuid.uuid4().hex
    if account.events(calendar_id).get(event_id) is not None:
        return refused(409, "duplicate", "The requested identifier already exists.")
    if not {"start", "end"} <= set(asked):
        return refused(400, "required", "Missing end time.")
    return httpx2.Response(200, json=account.put_event(calendar_id, event_id, asked))


def _change(request: httpx2.Request, account: Account, calendar_id: str, event_id: str) -> httpx2.Response:
    event = account.events(calendar_id).get(event_id)
    if event is None:
        return refused(404, "notFound", "Not Found")
    if event["status"] == "cancelled" and request.method == "DELETE":
        return refused(410, "deleted", "Resource has been deleted")
    if request.headers.get("if-match", event["etag"]) not in {event["etag"], "*"}:
        return refused(412, "conditionNotMet", "Precondition Failed")
    if request.method == "DELETE":
        account.delete_event(calendar_id, event_id)
        return httpx2.Response(204)
    if request.method not in {"PATCH", "PUT"}:
        return refused(404, "notFound", "Not Found")
    asked = json.loads(request.content)
    # PATCH changes what it names, and removes what it sets to null; PUT replaces the event
    content = event | asked if request.method == "PATCH" else asked
    content = {name: value for name, value in content.items() if value is not None}
    return httpx2.Response(200, json=account.put_event(calendar_id, event_id, content))
