"""Writing one event to a Google calendar, or the Jess calendar itself. What may be written is the broker's to say."""

from collections.abc import Mapping
from datetime import UTC, date, datetime
from http import HTTPStatus
from typing import Any
from urllib.parse import quote
from uuid import UUID

from pydantic import BaseModel, Field, ValidationError

from jess.providers.events import DESCRIPTION_LENGTH, PLACE_LENGTH, TITLE_LENGTH
from jess.providers.google.answers import read
from jess.providers.google.events import OneEvent, When, plain
from jess.providers.link import Answer, Link
from jess.providers.problems import Api
from jess.providers.writing import CalendarRef, EventChangedError, EventContent, KeptEvent
from shared.calendar_contract import JESS_CALENDAR_NAME, JESS_PROPERTY, marker_of
from shared.sign_in_contract import Permission

_CALENDARS = "https://www.googleapis.com/calendar/v3/calendars"
_NOBODY_EMAILED = {"sendUpdates": "none"}
_ABOUT = "Jess plans your tasks here. Keep the line below: it is how Jess finds this calendar again."
# The event isn't the one the write was for, or no longer there; on a new one, its id is taken
_ANOTHER_VERSION = frozenset(
    {HTTPStatus.PRECONDITION_FAILED, HTTPStatus.NOT_FOUND, HTTPStatus.GONE, HTTPStatus.CONFLICT}
)


class _Made(BaseModel):
    id: str = Field(min_length=1)


class _Changed(_Made):
    etag: str


class Writing:
    def __init__(self, link: Link, project: str) -> None:
        self._link = link
        self._project = project

    async def make_jess_calendar(self, instance: UUID, zone: str) -> str:
        body = {
            "summary": JESS_CALENDAR_NAME,
            "description": f"{_ABOUT}\n{marker_of(instance)}",
            "timeZone": zone,
        }
        answer = await self._link.send("POST", _CALENDARS, {}, body)
        return self._read(answer, _Made, Permission.JESS_CALENDAR).id

    async def read_event(self, calendar: CalendarRef, event_id: str) -> KeptEvent | None:
        answer = await self._link.get(_address(calendar, event_id), {})
        if answer.status in {HTTPStatus.NOT_FOUND, HTTPStatus.GONE}:
            return None
        event = self._read(answer, OneEvent, Permission.EVENTS_READ)
        return KeptEvent(etag=event.etag, deleted=event.status == "cancelled", content=_content(event))

    async def create_event(self, calendar: CalendarRef, event_id: str, content: EventContent) -> None:
        body = {"id": event_id} | _body(content)
        self._done(await self._link.send("POST", _address(calendar), _NOBODY_EMAILED, body), calendar, _Made)

    async def change_event(self, calendar: CalendarRef, event_id: str, etag: str, content: EventContent) -> str:
        # Google keeps what a change doesn't name: the other form of a time, and the item's id, are emptied
        body = _body(content) | {"start": _time(content.starts_on, content.starts_at, both=True)}
        body |= {"end": _time(content.ends_on, content.ends_at, both=True), "status": "confirmed"}
        if content.item_id is None:
            body["extendedProperties"] = {"private": {JESS_PROPERTY: None}}
        address = _address(calendar, event_id)
        answer = await self._link.send("PATCH", address, _NOBODY_EMAILED, body, etag=etag)
        return self._done(answer, calendar, _Changed).etag

    async def delete_event(self, calendar: CalendarRef, event_id: str, etag: str) -> None:
        address = _address(calendar, event_id)
        answer = await self._link.send("DELETE", address, _NOBODY_EMAILED, None, etag=etag)
        if answer.status != HTTPStatus.NO_CONTENT:
            self._done(answer, calendar, _Made)

    def _done[T: _Made](self, answer: Answer, calendar: CalendarRef, content: type[T]) -> T:
        if answer.status in _ANOTHER_VERSION:
            raise EventChangedError
        return self._read(answer, content, Permission.OWN_EVENTS_WRITE if calendar.main else Permission.JESS_CALENDAR)

    def _read[T: BaseModel](self, answer: Answer, content: type[T], needs: Permission) -> T:
        return read(answer, content, api=Api.CALENDARS, needs=needs, project=self._project)


def _address(calendar: CalendarRef, event_id: str | None = None) -> str:
    # The broker takes the main calendar under this name alone
    events = f"{_CALENDARS}/{'primary' if calendar.main else quote(calendar.external_id, safe='')}/events"
    return events if event_id is None else f"{events}/{event_id}"


def _body(content: EventContent) -> dict[str, Any]:
    body: dict[str, Any] = {
        "summary": content.title,
        "description": content.description,
        "location": content.place,
        "start": _time(content.starts_on, content.starts_at),
        "end": _time(content.ends_on, content.ends_at),
        "transparency": "opaque" if content.busy else "transparent",
    }
    if content.item_id is not None:
        body["extendedProperties"] = {"private": {JESS_PROPERTY: str(content.item_id)}}
    return body


def _time(day: date | None, at: datetime | None, *, both: bool = False) -> Mapping[str, str | None]:
    form = {
        "date": day.isoformat() if day else None,
        "dateTime": at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if at else None,
    }
    return form if both else {name: value for name, value in form.items() if value}


def _content(event: OneEvent) -> EventContent | None:
    start, end = event.start or When(), event.end or When()
    try:
        return EventContent(
            item_id=UUID(item) if (item := event.properties.private.get(JESS_PROPERTY)) else None,
            title=plain(event.summary, TITLE_LENGTH),
            description=plain(event.description, DESCRIPTION_LENGTH),
            place=plain(event.location, PLACE_LENGTH),
            starts_at=start.at,
            ends_at=end.at,
            starts_on=start.day,
            ends_on=end.day,
            busy=event.transparency != "transparent",
        )
    except ValidationError, ValueError:
        return None
