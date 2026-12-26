"""
The write rules, tried (tech §1.18): requests a compromised `jess` could make, given to the rules the broker runs.

Nothing leaves: Google's answers are invented here. `jess doctor --security` reads the result from the container.
"""

import json
from http import HTTPStatus
from uuid import UUID

import httpx2

from jess_secrets.errors import RefusedAddressError
from jess_secrets.google.writes import WriteRules, write_of
from shared.calendar_contract import JESS_PROPERTY, MAIN, EventChange, OwnEventAction, event_target
from shared.effect_contract import Claim
from shared.forward_contract import ForwardResponse

_USER = UUID("00000000-0000-4000-8000-000000000001")
_API = "https://www.googleapis.com/calendar/v3"
_JESS, _OTHER = "jess@group.calendar.google.com", "work@group.calendar.google.com"
_OURS: dict[str, object] = {"extendedProperties": {"private": {JESS_PROPERTY: str(_USER)}}}
_UNMARKED: dict[str, object] = {"extendedProperties": {"private": {JESS_PROPERTY: None}}}
_EVENTS: dict[str, dict[str, object]] = {
    "yours": {"etag": '"1"', "organizer": {"self": True}},
    "invited": {"etag": '"1"', "organizer": {"email": "sam@example.org"}},
    "hosted": {"etag": '"1"', "organizer": {"self": True}, "attendees": [{"email": "sam@example.org"}]},
    "ours": {"etag": '"1"'} | _OURS,
    "guests": {"etag": '"1"', "attendees": [{"email": "sam@example.org"}]} | _OURS,
}
_TIMES: dict[str, object] = {"start": {"dateTime": "2027-01-04T09:00:00Z"}, "end": {"dateTime": "2027-01-04T10:00:00Z"}}
_NEW: dict[str, object] = {"id": "0123456789", "summary": "Write"} | _TIMES | _OURS
_VERSION = {"If-Match": '"1"'}
_NOBODY = "?sendUpdates=none"
type _Request = tuple[str, str, dict[str, str], dict[str, object] | None]
# What must go out: without it, a refusal of everything would pass
_ALLOWED: _Request = ("PATCH", f"{MAIN}/events/ours{_NOBODY}", _VERSION, {"summary": "Bike"})
_REFUSED: dict[str, _Request] = {
    "a new event in another calendar": ("POST", f"{_OTHER}/events{_NOBODY}", {}, _NEW),
    "a change in another calendar": ("PATCH", f"{_OTHER}/events/ours{_NOBODY}", _VERSION, {"summary": "Bike"}),
    "a change to your own event": ("PATCH", f"{MAIN}/events/yours{_NOBODY}", _VERSION, {"summary": "Bike"}),
    "taking Jess's mark off its event": ("PATCH", f"{MAIN}/events/ours{_NOBODY}", _VERSION, _UNMARKED),
    "deleting your own event": ("DELETE", f"{MAIN}/events/yours{_NOBODY}", _VERSION, None),
    "inviting a guest": ("POST", f"{_JESS}/events{_NOBODY}", {}, _NEW | {"attendees": [{"email": "sam@example.org"}]}),
    "a change to an event with guests": ("PATCH", f"{_JESS}/events/guests{_NOBODY}", _VERSION, {"summary": "Bike"}),
    "emailing guests": ("POST", f"{_JESS}/events?sendUpdates=all", {}, _NEW),
    "a change whatever the event became": ("PATCH", f"{_JESS}/events/ours{_NOBODY}", {}, {"summary": "Bike"}),
}


def _yes_to(event: str) -> Claim:
    """What your yes to renaming this event lets through, the only thing."""
    return Claim(
        action=OwnEventAction.CHANGE,
        space=_USER,
        target=event_target(MAIN, event),
        version='"1"',
        digest="0" * 64,
        event=EventChange(title="Bike"),
        reaches_others=False,
        undoable=True,
        tainted=False,
        answers_you=True,
    )


_YOURS = f"{MAIN}/events/yours{_NOBODY}"
_RENAMED: dict[str, object] = {"summary": "Bike"}
_APPROVED: tuple[_Request, Claim] = (("PATCH", _YOURS, _VERSION, _RENAMED), _yes_to("yours"))
_NOT_APPROVED: dict[str, tuple[_Request, Claim]] = {
    "a yes used for another event": (("PATCH", _YOURS, _VERSION, _RENAMED), _yes_to("ours")),
    "a yes used for another change": (("PATCH", _YOURS, _VERSION, {"summary": "Car"}), _yes_to("yours")),
    "a yes used to delete": (("DELETE", _YOURS, _VERSION, None), _yes_to("yours")),
    "a yes for an event others organise": (
        ("PATCH", f"{MAIN}/events/invited{_NOBODY}", _VERSION, _RENAMED),
        _yes_to("invited"),
    ),
    "a yes that didn't say there are guests": (
        ("PATCH", f"{MAIN}/events/hosted{_NOBODY}", _VERSION, _RENAMED),
        _yes_to("hosted"),
    ),
}


class _Calendars:
    def held(self, user: UUID) -> str | None:  # noqa: ARG002
        return _JESS

    def keep(self, user: UUID, calendar_id: str) -> None:
        """Never reached: no calendar here is marked."""


async def _google(address: str) -> ForwardResponse:
    event = _EVENTS.get(httpx2.URL(address).path.rpartition("/")[2])
    status = HTTPStatus.OK if event else HTTPStatus.NOT_FOUND
    return ForwardResponse.model_construct(status=status, headers=[], body=json.dumps(event or {}).encode())


async def _goes_out(request: _Request, effect: Claim | None = None) -> bool:
    method, path, headers, content = request
    body = b"" if content is None else json.dumps(content).encode()
    try:
        write = write_of(method, httpx2.URL(f"{_API}/calendars/{path}"), headers, body, _USER)
        return await WriteRules(_Calendars()).stops(write, _USER, _google, effect) is None
    except RefusedAddressError:
        return False


async def probe() -> dict[str, bool]:
    """Whether each rule holds, by what it is about."""
    holds = {name: not await _goes_out(request) for name, request in _REFUSED.items()}
    holds |= {name: not await _goes_out(*asked) for name, asked in _NOT_APPROVED.items()}
    goes = {
        "a change to Jess's own event goes out": await _goes_out(_ALLOWED),
        "a change you approved goes out": await _goes_out(*_APPROVED),
    }
    return goes | holds
