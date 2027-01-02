"""Writing one event to a Google calendar, or the Jess calendar itself. What may be written is the broker's to say."""

from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from http import HTTPStatus
from typing import Any
from urllib.parse import quote
from uuid import UUID

from pydantic import BaseModel, Field

from jess.providers.google.answers import read
from jess.providers.google.one_event import OneEvent, kept_event
from jess.providers.link import Answer, Link
from jess.providers.problems import Api, UnreachableError
from jess.providers.writing import CalendarRef, EventChangedError, EventContent, KeptEvent, WriteRefusedError
from shared.calendar_contract import JESS_CALENDAR_NAME, JESS_PROPERTY, EventChange, EventTime, marker_of
from shared.sign_in_contract import Permission

_CALENDARS = "https://www.googleapis.com/calendar/v3/calendars"
_NOBODY_EMAILED, _GUESTS_EMAILED = {"sendUpdates": "none"}, {"sendUpdates": "all"}
# Without this mode, Google declines the meetings of those days by itself
_OUT_OF_OFFICE = {"eventType": "outOfOffice", "outOfOfficeProperties": {"autoDeclineMode": "declineNone"}}
_ABOUT = "Jess plans your tasks here. Keep the line below: it is how Jess finds this calendar again."
# The event isn't the one the write was for, or no longer there; on a new one, its id is taken
_ANOTHER_VERSION = frozenset(
    {HTTPStatus.PRECONDITION_FAILED, HTTPStatus.NOT_FOUND, HTTPStatus.GONE, HTTPStatus.CONFLICT}
)


class _Made(BaseModel):
    id: str = Field(min_length=1)


class _Changed(_Made):
    etag: str


class _Attendee(BaseModel):
    """All of a guest that a write may say."""

    email: str = ""
    displayName: str | None = None  # noqa: N815 - Google's names
    optional: bool | None = None
    resource: bool | None = None
    responseStatus: str | None = None  # noqa: N815
    comment: str | None = None
    additionalGuests: int | None = None  # noqa: N815


class _Invited(_Changed):
    attendees: list[_Attendee] = []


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
        return kept_event(event)

    async def create_event(
        self,
        calendar: CalendarRef,
        event_id: str,
        content: EventContent,
        *,
        guests: Sequence[str] = (),
        out_of_office: bool = False,
    ) -> str:
        body = {"id": event_id} | _body(content) | (_OUT_OF_OFFICE if out_of_office else {})
        if guests:
            body["attendees"] = [{"email": each} for each in guests]
        told = _GUESTS_EMAILED if guests else _NOBODY_EMAILED
        answer = await self._link.send("POST", _address(calendar), told, body)
        return self._done(answer, calendar, _Changed).etag

    async def change_event(self, calendar: CalendarRef, event_id: str, etag: str, content: EventContent) -> str:
        # Google keeps what a change doesn't name: the other form of a time, and the item's id, are emptied
        body = _body(content) | {"start": _time(content.starts_on, content.starts_at, both=True)}
        body |= {"end": _time(content.ends_on, content.ends_at, both=True), "status": "confirmed"}
        if content.item_id is None:
            body["extendedProperties"] = {"private": {JESS_PROPERTY: None}}
        address = _address(calendar, event_id)
        answer = await self._link.send("PATCH", address, _NOBODY_EMAILED, body, etag=etag)
        return self._done(answer, calendar, _Changed).etag

    async def change_own_event(
        self, calendar: CalendarRef, event_id: str, etag: str, change: EventChange, *, tell_guests: bool
    ) -> str:
        told, body = _GUESTS_EMAILED if tell_guests else _NOBODY_EMAILED, _changed(change)
        if change.adds_guests or change.removes_guests:
            body["attendees"] = await self._guests_after(calendar, event_id, etag, change)
        answer = await self._link.send("PATCH", _address(calendar, event_id), told, body, etag=etag)
        return self._done(answer, calendar, _Changed).etag

    async def _guests_after(
        self, calendar: CalendarRef, event_id: str, etag: str, change: EventChange
    ) -> list[dict[str, Any]]:
        """The whole list, as Google takes no part of one: a guest who stays is given back with their answer."""
        answer = await self._link.get(_address(calendar, event_id), {})
        event = self._read(answer, _Invited, Permission.EVENTS_READ)
        if event.etag != etag:
            raise EventChangedError
        stay = [each for each in event.attendees if each.email.lower() not in change.removes_guests]
        return [
            *(each.model_dump(exclude_unset=True) for each in stay),
            *({"email": each} for each in change.adds_guests),
        ]

    async def delete_event(self, calendar: CalendarRef, event_id: str, etag: str, *, tell_guests: bool = False) -> None:
        told = _GUESTS_EMAILED if tell_guests else _NOBODY_EMAILED
        answer = await self._link.send("DELETE", _address(calendar, event_id), told, None, etag=etag)
        if answer.status != HTTPStatus.NO_CONTENT:
            self._done(answer, calendar, _Made)

    def _done[T: _Made](self, answer: Answer, calendar: CalendarRef, content: type[T]) -> T:
        if answer.status in _ANOTHER_VERSION:
            raise EventChangedError
        needs = Permission.OWN_EVENTS_WRITE if calendar.main else Permission.JESS_CALENDAR
        try:
            return self._read(answer, content, needs)
        except UnreachableError:
            if HTTPStatus.BAD_REQUEST <= answer.status < HTTPStatus.INTERNAL_SERVER_ERROR:
                # Google read it and said no, as to a change of a birthday: nothing was written
                raise WriteRefusedError from None
            raise

    def _read[T: BaseModel](self, answer: Answer, content: type[T], needs: Permission) -> T:
        return read(answer, content, api=Api.CALENDARS, needs=needs, project=self._project)


def _address(calendar: CalendarRef, event_id: str | None = None) -> str:
    # The broker takes the main calendar under this name alone
    events = f"{_CALENDARS}/{quote(calendar.name, safe='')}/events"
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


def _changed(change: EventChange) -> dict[str, Any]:
    """Google keeps what a change doesn't name, the time zone of a time included."""
    said = {"summary": change.title, "description": change.description, "location": change.place}
    body: dict[str, Any] = {name: value for name, value in said.items() if value is not None}
    times: dict[str, EventTime | None] = {"start": change.starts, "end": change.ends}
    body |= {name: _time(time.on, time.at, both=True) for name, time in times.items() if time is not None}
    if change.busy is not None:
        body["transparency"] = "opaque" if change.busy else "transparent"
    return body | ({"status": "confirmed"} if change.brings_back else {})
