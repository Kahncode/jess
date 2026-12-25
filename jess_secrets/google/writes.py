"""
The only writes the broker sends with a Google token (tech §5.1, D39), checked here whatever `jess` says.

- a new calendar, with this instance's marker;
- any event of the Jess calendar (`jess_secrets.google.jess_calendar`);
- on the account's main calendar, named `primary`, an event Jess created: a new one that carries its item's id, or one
  that Google says carries it, and keeps one.

None touches guests, and each says that nobody is emailed, since Google's default is to email them. A change or a deletion
names the version it is of (`If-Match`): the event is read first, and that very version must have no guest.

What is sent is written again from what was checked, so nothing is read one way here and another way at Google.
"""

import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from http import HTTPStatus
from typing import Annotated, Literal, Protocol
from urllib.parse import quote, unquote
from uuid import UUID

import httpx2
from pydantic import BaseModel, Field, StringConstraints, ValidationError
from starlette.concurrency import run_in_threadpool

from jess_secrets.errors import RefusedAddressError
from jess_secrets.google.allowlist import CALENDAR_HOST, EVENT, EVENTS, Address
from jess_secrets.google.jess_calendar import Entry
from shared.calendar_contract import JESS_CALENDAR_NAME, JESS_PROPERTY, instance_in
from shared.forward_contract import ForwardResponse
from shared.secrets_contract import Data

# How Google names the main calendar of whichever account asks
MAIN = "primary"
_API = f"https://{CALENDAR_HOST}/calendar/v3"
_CALENDARS = Address(CALENDAR_HOST, ("calendar", "v3", "calendars"), frozenset())
_NEW_EVENT = Address(CALENDAR_HOST, EVENTS, frozenset({"sendUpdates"}))
_EVENT = Address(CALENDAR_HOST, EVENT, frozenset({"sendUpdates"}))
_NOBODY_EMAILED = "sendUpdates=none"
_HEADERS = frozenset({"accept", "content-type", "if-match"})
# One version, never `*` or a list
_ETAG = re.compile(r'"[^"\\,\s]{1,200}"')

type Ask = Callable[[str], Awaitable[ForwardResponse]]


class _When(Data):
    date: Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")] | None = None
    dateTime: (  # noqa: N815 - Google's name
        Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")] | None
    ) = None


class _Private(Data):
    item: Annotated[UUID, Field(alias=JESS_PROPERTY)]


class _Properties(Data):
    private: _Private


class _ChangedPrivate(Data):
    # None takes it off
    item: Annotated[UUID | None, Field(alias=JESS_PROPERTY)]


class _ChangedProperties(Data):
    private: _ChangedPrivate


class _Change(Data):
    """Every field Jess may write. No guest, meeting room, attachment, colour or repetition."""

    summary: Annotated[str, StringConstraints(max_length=1000)] = ""
    description: Annotated[str, StringConstraints(max_length=8192)] = ""
    location: Annotated[str, StringConstraints(max_length=1000)] = ""
    start: _When | None = None
    end: _When | None = None
    transparency: Literal["opaque", "transparent"] = "opaque"
    # Brings a deleted one back
    status: Literal["confirmed"] = "confirmed"
    extendedProperties: _ChangedProperties | None = None  # noqa: N815

    @property
    def takes_item_off(self) -> bool:
        given = self.extendedProperties
        return "extendedProperties" in self.model_fields_set and (given is None or given.private.item is None)


class _NewEvent(_Change):
    id: Annotated[str, StringConstraints(pattern=r"^[a-v0-9]{5,1024}$")]
    start: _When  # pyright: ignore[reportGeneralTypeIssues, reportIncompatibleVariableOverride]
    end: _When  # pyright: ignore[reportGeneralTypeIssues, reportIncompatibleVariableOverride]
    extendedProperties: _Properties  # noqa: N815  # pyright: ignore[reportGeneralTypeIssues, reportIncompatibleVariableOverride]


class _NewCalendar(Data):
    summary: Annotated[str, StringConstraints(pattern=f"^{JESS_CALENDAR_NAME}$")]
    description: Annotated[str, StringConstraints(max_length=1000)]
    timeZone: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_+/-]{1,64}$")]  # noqa: N815


class _KeptProperties(BaseModel):
    private: dict[str, str] = {}


class _Kept(BaseModel):
    """An event as it is at Google: whose it is, and whether it has guests."""

    etag: str
    attendees: list[object] = []
    attendees_omitted: bool = Field(default=False, alias="attendeesOmitted")
    properties: _KeptProperties = Field(default=_KeptProperties(), alias="extendedProperties")


@dataclass(frozen=True)
class Write:
    """A write whose own form is in order: where it goes is checked next (`WriteRules`)."""

    # None: a new calendar
    calendar_id: str | None
    # None: a new event
    event_id: str | None
    etag: str | None
    body: bytes
    # The event is no longer marked as one Jess made for an item: in the Jess calendar only
    takes_item_off: bool = False

    @property
    def headers(self) -> dict[str, str]:
        content = {"Content-Type": "application/json"} if self.body else {}
        return content | ({"If-Match": self.etag} if self.etag else {})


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
    if method == "POST" and etag is None:
        if _CALENDARS.allows(url) and not query:
            calendar = _checked(_NewCalendar, body)
            if instance_in(calendar.description) != user:
                raise RefusedAddressError
            return Write(None, None, None, _written(calendar))
        if _NEW_EVENT.allows(url) and query == _NOBODY_EMAILED:
            return Write(parts[3], None, None, _written(_checked(_NewEvent, body)))
    versioned = etag is not None and _ETAG.fullmatch(etag) is not None
    if versioned and _EVENT.allows(url) and query == _NOBODY_EMAILED:
        if method == "PATCH":
            change = _checked(_Change, body)
            return Write(parts[3], parts[5], etag, _written(change), change.takes_item_off)
        if method == "DELETE" and not body:
            return Write(parts[3], parts[5], etag, b"")
    raise RefusedAddressError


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

    async def stops(self, write: Write, user: UUID, ask: Ask) -> ForwardResponse | None:
        """
        Google's answer that ends the write before it is sent, None when it may go. Raises `RefusedAddressError`.

        `ask`: reads one of Google's addresses with the account's own access.
        """
        if write.calendar_id is None:
            return None
        main = write.calendar_id == MAIN
        if write.takes_item_off if main else not await self._is_jess_calendar(write.calendar_id, user, ask):
            raise RefusedAddressError
        if write.event_id is None:
            return None
        fields = "etag,attendees,attendeesOmitted,extendedProperties(private)"
        address = f"{_API}/calendars/{quote(write.calendar_id, safe='')}/events/{write.event_id}?fields={fields}"
        answer = await ask(address)
        if answer.status != HTTPStatus.OK:
            return answer
        kept = _read(_Kept, answer)
        if kept.attendees or kept.attendees_omitted or (main and not kept.properties.private.get(JESS_PROPERTY)):
            raise RefusedAddressError
        if kept.etag != write.etag:
            # What was checked isn't the version it is for: as Google itself would answer
            return ForwardResponse.model_construct(status=HTTPStatus.PRECONDITION_FAILED, headers=[], body=b"")
        return None

    async def adopt(self, calendar_id: str, user: UUID, ask: Ask) -> None:
        """You said that this one is Jess's: keep it, if it could be. Raises `RefusedAddressError` otherwise."""
        if await run_in_threadpool(self._calendars.held, user) == calendar_id:
            return
        entry = await _entry(calendar_id, ask)
        if entry is None or not entry.may_be_adopted():
            raise RefusedAddressError
        await run_in_threadpool(self._calendars.keep, user, calendar_id)

    async def _is_jess_calendar(self, calendar_id: str, user: UUID, ask: Ask) -> bool:
        if await run_in_threadpool(self._calendars.held, user) == calendar_id:
            return True
        entry = await _entry(calendar_id, ask)
        if entry is None or not entry.is_marked(user):
            return False
        await run_in_threadpool(self._calendars.keep, user, calendar_id)
        return True


async def _entry(calendar_id: str, ask: Ask) -> Entry | None:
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
