"""
A Google calendar's events, from the Calendar API: whole, or what changed since a sync token.

Google expands the repeating ones (`singleEvents`). A read of the changes must repeat the first one's parameters, except
its period, which Google keeps with the token.
"""

import unicodedata
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from http import HTTPStatus
from typing import Any, Literal
from urllib.parse import quote

import httpx2
from pydantic import AwareDatetime, BaseModel, Field

from jess.providers.events import (
    DESCRIPTION_LENGTH,
    LINK_LENGTH,
    PLACE_LENGTH,
    TITLE_LENGTH,
    CalendarEvent,
    EventKind,
    EventStatus,
    Period,
    ReadEvents,
    Reply,
    TokenRefusedError,
)
from jess.providers.google.answers import read
from jess.providers.link import Link
from jess.providers.mail import ADDRESS_LENGTH
from jess.providers.problems import Api, CalendarClosedError, UnreachableError
from shared.calendar_contract import JESS_PROPERTY
from shared.core.logging import get_logger
from shared.sign_in_contract import Permission

# With descriptions of up to 8 KB, a page of more could pass what the broker takes
_PAGE = "250"
_MAX_PAGES = 200
_CONTROL = frozenset({"Cc", "Cs"})
_FIELDS = (
    "nextPageToken,nextSyncToken,items(id,status,etag,htmlLink,eventType,iCalUID,recurringEventId,summary,description,location,"
    "start(date,dateTime),end(date,dateTime),transparency,creator(email),organizer(email),guestsCanModify,"
    "attendees(self,email,resource,responseStatus),extendedProperties(private))"
)
_ALWAYS = {"maxResults": _PAGE, "singleEvents": "true", "fields": _FIELDS}
_LINK_HOSTS = frozenset({"www.google.com", "calendar.google.com"})
_KINDS = {
    "default": EventKind.NORMAL,
    "outOfOffice": EventKind.OUT_OF_OFFICE,
    "focusTime": EventKind.FOCUS_TIME,
    "workingLocation": EventKind.WORKING_LOCATION,
    "birthday": EventKind.BIRTHDAY,
    "fromGmail": EventKind.FROM_MAIL,
}
_REPLIES = {
    "accepted": Reply.ACCEPTED,
    "tentative": Reply.TENTATIVE,
    "declined": Reply.DECLINED,
    "needsAction": Reply.WAITING,
}


class When(BaseModel):
    day: date | None = Field(default=None, alias="date")
    at: AwareDatetime | None = Field(default=None, alias="dateTime")
    zone: str | None = Field(default=None, alias="timeZone")


class _Person(BaseModel):
    email: str = ""


class _Guest(BaseModel):
    is_self: bool = Field(default=False, alias="self")
    email: str = ""
    resource: bool = False
    answer: Literal["accepted", "tentative", "declined", "needsAction"] = Field(
        default="needsAction", alias="responseStatus"
    )


class Properties(BaseModel):
    private: dict[str, str] = {}


class _Cancelled(BaseModel):
    """A deleted event: often its id alone."""

    id: str = Field(min_length=1)
    status: Literal["cancelled"]


class _Event(BaseModel):
    id: str = Field(min_length=1)
    status: Literal["confirmed", "tentative"] = "confirmed"
    etag: str = ""
    link: str = Field(default="", alias="htmlLink")
    event_type: str = Field(default="default", alias="eventType")
    uid: str | None = Field(default=None, alias="iCalUID")
    series_id: str | None = Field(default=None, alias="recurringEventId")
    summary: str = ""
    description: str = ""
    location: str = ""
    start: When
    end: When
    transparency: str = "opaque"
    creator: _Person = _Person()
    organizer: _Person = _Person()
    guests_can_modify: bool = Field(default=False, alias="guestsCanModify")
    attendees: list[_Guest] = []
    properties: Properties = Field(default=Properties(), alias="extendedProperties")


class _Page(BaseModel):
    items: list[_Cancelled | _Event] = []
    next_page_token: str | None = Field(default=None, alias="nextPageToken")
    next_sync_token: str | None = Field(default=None, alias="nextSyncToken")


class Events:
    def __init__(self, link: Link, project: str) -> None:
        self._link = link
        self._project = project

    async def whole(self, calendar_id: str, period: Period) -> ReadEvents:
        return await self._read(calendar_id, {"timeMin": _time(period.starts_at), "timeMax": _time(period.ends_at)})

    async def changes(self, calendar_id: str, token: str) -> ReadEvents:
        return await self._read(calendar_id, {"syncToken": token})

    async def _read(self, calendar_id: str, asked: Mapping[str, str]) -> ReadEvents:
        address = f"https://www.googleapis.com/calendar/v3/calendars/{quote(calendar_id, safe='')}/events"
        parameters = {**_ALWAYS, **asked}
        # By id, the last one said wins: an event may change between two pages
        found: dict[str, _Cancelled | _Event] = {}
        for _ in range(_MAX_PAGES):
            page = await self._page(address, parameters)
            for item in page.items:
                found.pop(item.id, None)
                found[item.id] = item
            if page.next_page_token is None:
                events = tuple(_event(item) for item in found.values() if isinstance(item, _Event))
                removed = tuple(item.id for item in found.values() if isinstance(item, _Cancelled))
                return ReadEvents(events=events, removed=removed, token=page.next_sync_token)
            parameters["pageToken"] = page.next_page_token
        get_logger().warning("A Google calendar's events don't end", pages=_MAX_PAGES)
        raise UnreachableError

    async def _page(self, address: str, parameters: Mapping[str, str]) -> _Page:
        answer = await self._link.get(address, parameters)
        # 410 for a token too old, 400 for one it can't read
        if "syncToken" in parameters and answer.status in {HTTPStatus.GONE, HTTPStatus.BAD_REQUEST}:
            raise TokenRefusedError
        try:
            return read(answer, _Page, api=Api.CALENDARS, needs=Permission.EVENTS_READ, project=self._project)
        except UnreachableError:
            if answer.status in {HTTPStatus.FORBIDDEN, HTTPStatus.NOT_FOUND}:
                raise CalendarClosedError from None
            raise


def _time(at: datetime) -> str:
    return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _event(event: _Event) -> CalendarEvent:
    mine = next((guest.answer for guest in event.attendees if guest.is_self), None)
    return CalendarEvent(
        external_id=event.id,
        series_id=event.series_id or None,
        uid=event.uid or None,
        title=plain(event.summary, TITLE_LENGTH),
        description=plain(event.description, DESCRIPTION_LENGTH),
        place=plain(event.location, PLACE_LENGTH),
        **_times(event),
        busy=event.transparency != "transparent",
        status=EventStatus(event.status),
        reply=_REPLIES[mine] if mine else None,
        kind=_KINDS.get(event.event_type, EventKind.OTHER),
        etag=event.etag,
        link=_link(event.link),
        made_by_jess=JESS_PROPERTY in event.properties.private,
        author=event.creator.email.lower() or None,
        organizer=event.organizer.email.lower() or None,
        guests=_guests(event),
        guests_can_edit=event.guests_can_modify,
    )


def _guests(event: _Event) -> tuple[str, ...]:
    others = (each for each in event.attendees if not each.is_self and not each.resource and each.answer != "declined")
    addresses = (plain(each.email, ADDRESS_LENGTH).strip().lower() for each in others)
    return tuple(sorted({each for each in addresses if "@" in each}))


def _times(event: _Event) -> dict[str, Any]:
    """At times or on whole days. An event that ends before it starts, as an old import may, is as short as can be."""
    if event.start.at is not None and event.end.at is not None:
        return {"starts_at": event.start.at, "ends_at": max(event.start.at, event.end.at)}
    if event.start.day is not None and event.end.day is not None:
        return {"starts_on": event.start.day, "ends_on": max(event.start.day + timedelta(days=1), event.end.day)}
    get_logger().warning("A Google event has no readable time")
    raise UnreachableError


def _link(address: str) -> str | None:
    """Google's own page of an event, or nothing: the app opens it, so it is never another site's."""
    try:
        url = httpx2.URL(address)
    except httpx2.InvalidURL:
        return None
    ours = url.scheme == "https" and url.host in _LINK_HOSTS and not url.userinfo and len(address) <= LINK_LENGTH
    return address if ours else None


def page_for(link: str, address: str) -> str:
    """An event's page, opened as this account: a browser signed in to several opens it as the first one otherwise."""
    return str(httpx2.URL(link).copy_set_param("authuser", address))


def plain(text: str, length: int) -> str:
    """Without control characters, some of which PostgreSQL refuses, except the lines and tabs."""
    return "".join(each for each in text if each in "\n\t" or unicodedata.category(each) not in _CONTROL)[:length]
