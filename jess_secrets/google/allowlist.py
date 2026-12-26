"""
The only reads the broker sends with a Google token (tech §1.5): the calendar list, events and contacts.

The few writes it sends are in `jess_secrets.google.writes`, and all that goes to Gmail in `jess_secrets.google.mail`.

Each is a method, a host and a path, with the parameters it may carry. The path is matched as it will be sent, after
the address was normalized: a fixed part must be written exactly so, and a variable one must decode, once, to what an id
can be. So an encoded slash, dot or letter is refused instead of being read one way here and another way at Google.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote

import httpx2

from shared.sign_in_contract import Provider

CALENDAR_HOST = "www.googleapis.com"
PEOPLE_HOST = "people.googleapis.com"
GMAIL_HOST = "gmail.googleapis.com"
# What a request may say of itself. Google obeys `X-HTTP-Method-Override`, which would make a read a write
_HEADERS = frozenset({"accept", "if-none-match"})
# A calendar's id is an address, or `en.usa#holiday@group.v.calendar.google.com`. Never `.` or `..`
_CALENDAR_ID = re.compile(r"(?!\.{1,2}$)[A-Za-z0-9._@#+&'=~!-]{1,255}")
_EVENT_ID = re.compile(r"[A-Za-z0-9_-]{1,1024}")


@dataclass(frozen=True)
class Address:
    host: str
    path: tuple[str | re.Pattern[str], ...]
    parameters: frozenset[str]

    def allows(self, url: httpx2.URL) -> bool:
        raw_path, _, raw_query = url.raw_path.decode("ascii").partition("?")
        segments = raw_path.split("/")[1:]
        return (
            url.host == self.host
            and url.port is None
            and len(segments) == len(self.path)
            and all(_matches(part, segment) for part, segment in zip(self.path, segments, strict=True))
            and {name for name, _ in parse_qsl(raw_query, keep_blank_values=True)} <= self.parameters
        )


def _matches(part: str | re.Pattern[str], segment: str) -> bool:
    return segment == part if isinstance(part, str) else part.fullmatch(unquote(segment)) is not None


_PAGED = frozenset({"fields", "maxResults", "pageToken", "syncToken"})
EVENTS = ("calendar", "v3", "calendars", _CALENDAR_ID, "events")
EVENT = (*EVENTS, _EVENT_ID)
READS = (
    Address(
        CALENDAR_HOST,
        ("calendar", "v3", "users", "me", "calendarList"),
        _PAGED | {"minAccessRole", "showDeleted", "showHidden"},
    ),
    Address(CALENDAR_HOST, ("calendar", "v3", "users", "me", "calendarList", _CALENDAR_ID), frozenset({"fields"})),
    Address(
        CALENDAR_HOST,
        EVENTS,
        _PAGED | {"orderBy", "showDeleted", "singleEvents", "timeMax", "timeMin", "timeZone", "updatedMin"},
    ),
    Address(CALENDAR_HOST, EVENT, frozenset({"fields", "timeZone"})),
    Address(
        PEOPLE_HOST,
        ("v1", "people", "me", "connections"),
        frozenset({"fields", "pageSize", "pageToken", "personFields", "requestSyncToken", "syncToken"}),
    ),
    Address(PEOPLE_HOST, ("v1", "people:searchContacts"), frozenset({"fields", "pageSize", "query", "readMask"})),
)


def is_google(connection: str) -> bool:
    return connection.partition(":")[0] == Provider.GOOGLE


def allows(method: str, url: httpx2.URL, headers: Mapping[str, str], body: bytes) -> bool:
    if method != "GET" or body or not {name.lower() for name in headers} <= _HEADERS:
        return False
    return any(read.allows(url) for read in READS)
