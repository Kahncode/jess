"""
The only writes the broker sends with a Google token (tech §5.1, D39), checked here whatever `jess` says.

- a new calendar, with this instance's marker;
- any event of the Jess calendar (`jess_secrets.google.jess_calendar`);
- on the account's main calendar, named `primary`, an event Jess created: a new one that carries its item's id, or one
  that Google says carries it, and keeps one;
- an event of yours, only as an effect that you allowed (`jess_secrets.google.own_events`).

None but the last touches an event with guests, and each says that nobody is emailed, since Google's default is to email
them. A change or a deletion names the version it is of (`If-Match`): the event is read first, and checked at that version.

What is sent is written again from what was checked, so nothing is read one way here and another way at Google.
"""

import re
from collections.abc import Awaitable, Callable, Mapping
from http import HTTPStatus
from typing import Any, Protocol
from urllib.parse import quote, unquote
from uuid import UUID

import httpx2
from pydantic import BaseModel, ValidationError
from starlette.concurrency import run_in_threadpool

from jess_secrets.errors import RefusedAddressError
from jess_secrets.google.allowlist import CALENDAR_HOST, EVENT, EVENTS, Address
from jess_secrets.google.event_forms import Change, Kept, NewCalendar, NewEvent, Write
from jess_secrets.google.jess_calendar import Entry
from jess_secrets.google.own_events import check_kept, check_named, is_own_event
from shared.calendar_contract import MAIN, EventChange, instance_in
from shared.effect_contract import Claim
from shared.forward_contract import ForwardResponse
from shared.secrets_contract import Data

_API = f"https://{CALENDAR_HOST}/calendar/v3"
_CALENDARS = Address(CALENDAR_HOST, ("calendar", "v3", "calendars"), frozenset())
_NEW_EVENT = Address(CALENDAR_HOST, EVENTS, frozenset({"sendUpdates"}))
_EVENT = Address(CALENDAR_HOST, EVENT, frozenset({"sendUpdates"}))
# Whether the guests are emailed: always said
_EMAILS = {"sendUpdates=none": False, "sendUpdates=all": True}
_HEADERS = frozenset({"accept", "content-type", "if-match"})
# One version, never `*` or a list
_ETAG = re.compile(r'"[^"\\,\s]{1,200}"')

type Ask = Callable[[str], Awaitable[ForwardResponse]]


class Held(Protocol):
    def held(self, user: UUID) -> str | None: ...

    def keep(self, user: UUID, calendar_id: str) -> None: ...


def write_of(method: str, url: httpx2.URL, headers: Mapping[str, str], body: bytes, user: UUID) -> Write:
    """The write this request is. Raises `RefusedAddressError` for any other request."""
    given = {name.lower(): value for name, value in headers.items()}
    if len(given) != len(headers) or not given.keys() <= _HEADERS:
        raise RefusedAddressError
    path, _, query = url.raw_path.decode("ascii").partition("?")
    parts = [unquote(part) for part in path.split("/")[1:]]
    etag = given.get("if-match")
    if method == "POST" and etag is None and _CALENDARS.allows(url) and not query:
        calendar = _checked(NewCalendar, body)
        if instance_in(calendar.description) != user:
            raise RefusedAddressError
        return Write(None, None, None, _written(calendar))
    if (emails := _EMAILS.get(query)) is None:
        raise RefusedAddressError
    if method == "POST" and etag is None and _NEW_EVENT.allows(url):
        return _event_write(parts[3], None, None, _checked(NewEvent, body), emails=emails)
    if etag is not None and _ETAG.fullmatch(etag) and _EVENT.allows(url):
        if method == "PATCH":
            return _event_write(parts[3], parts[5], etag, _checked(Change, body), emails=emails)
        if method == "DELETE" and not body:
            return Write(parts[3], parts[5], etag, b"", EventChange(deletes=True), emails=emails)
    raise RefusedAddressError


def _event_write(calendar_id: str, event_id: str | None, etag: str | None, given: Change, *, emails: bool) -> Write:
    if "attendees" in given.model_fields_set and given.attendees is None:
        raise RefusedAddressError  # it would clear the list, and be read as leaving it alone
    try:
        change = given.says()
    except ValidationError:
        raise RefusedAddressError from None  # no such day
    marks: dict[str, Any] = {"about_item": given.about_item, "takes_item_off": given.takes_item_off}
    return Write(
        calendar_id, event_id, etag, _written(given), change, emails=emails, attendees=given.attendees, **marks
    )


def _checked[T: Data](form: type[T], body: bytes) -> T:
    try:
        return form.model_validate_json(body)
    except ValidationError:
        raise RefusedAddressError from None


def _written(content: Data) -> bytes:
    return content.model_dump_json(exclude_unset=True, by_alias=True).encode()


class WriteRules:
    def __init__(self, calendars: Held) -> None:
        self._calendars = calendars

    async def stops(self, write: Write, user: UUID, ask: Ask, effect: Claim | None = None) -> ForwardResponse | None:
        """
        Google's answer that ends the write before it is sent, None when it may go. Raises `RefusedAddressError`.

        `ask`: reads one of Google's addresses with the account's own access. `effect`: the one it is for, already found
        allowed; without one, only what is Jess's own may be written.
        """
        if write.calendar_id is None:
            return None
        if effect is not None and is_own_event(effect):
            check_named(write, effect)
            if not await self._is_yours(write.calendar_id, ask):
                raise RefusedAddressError
        elif (
            write.emails
            or write.change.out_of_office
            or write.attendees is not None
            or not await self._is_jesss_place(write, write.calendar_id, user, ask)
        ):
            raise RefusedAddressError
        if write.event_id is None:
            return None
        address = f"{_API}/calendars/{quote(write.calendar_id, safe='')}/events/{write.event_id}?fields={Kept.FIELDS}"
        answer = await ask(address)
        if answer.status != HTTPStatus.OK:
            return answer
        kept = _read(Kept, answer)
        if effect is not None and is_own_event(effect):
            check_kept(write, effect, kept)
        elif kept.attendees or kept.attendees_omitted or (write.calendar_id == MAIN and not kept.is_jesss):
            raise RefusedAddressError
        if kept.etag != write.etag:
            # What was checked isn't the version it is for: as Google itself would answer
            return ForwardResponse.model_construct(status=HTTPStatus.PRECONDITION_FAILED, headers=[], body=b"")
        return None

    async def _is_yours(self, calendar_id: str, ask: Ask) -> bool:
        """You own it. The main one only by its own name, which is how an effect's target has it."""
        if calendar_id == MAIN:
            return True
        entry = await entry_of(calendar_id, ask)
        return entry is not None and entry.access_role == "owner" and not entry.primary

    async def _is_jesss_place(self, write: Write, calendar_id: str, user: UUID, ask: Ask) -> bool:
        """Where Jess writes by itself: a new event carries its item's id, and one in your main calendar keeps it."""
        if write.event_id is None and not write.about_item:
            return False
        if calendar_id == MAIN:
            return not write.takes_item_off
        return await self._is_jess_calendar(calendar_id, user, ask)

    async def adopt(self, calendar_id: str, user: UUID, ask: Ask) -> None:
        """You said that this one is Jess's: keep it, if it could be. Raises `RefusedAddressError` otherwise."""
        if await run_in_threadpool(self._calendars.held, user) == calendar_id:
            return
        entry = await entry_of(calendar_id, ask)
        if entry is None or not entry.may_be_adopted():
            raise RefusedAddressError
        await run_in_threadpool(self._calendars.keep, user, calendar_id)

    async def _is_jess_calendar(self, calendar_id: str, user: UUID, ask: Ask) -> bool:
        if await run_in_threadpool(self._calendars.held, user) == calendar_id:
            return True
        entry = await entry_of(calendar_id, ask)
        if entry is None or not entry.is_marked(user):
            return False
        await run_in_threadpool(self._calendars.keep, user, calendar_id)
        return True


async def entry_of(calendar_id: str, ask: Ask) -> Entry | None:
    """The calendar in the account's list, None when it isn't there or can't be read: then it is never written to."""
    answer = await ask(f"{_API}/users/me/calendarList/{quote(calendar_id, safe='')}")
    if answer.status != HTTPStatus.OK:
        return None
    entry = _read(Entry, answer)
    return entry if entry.id == calendar_id else None


def _read[T: BaseModel](content: type[T], answer: ForwardResponse) -> T:
    try:
        return content.model_validate_json(answer.body)
    except ValidationError:
        raise RefusedAddressError from None
