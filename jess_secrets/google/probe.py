"""
The write rules, tried (tech §1.18): requests a compromised `jess` could make, given to the rules the broker runs.

First what allows an effect, your yes or a rule (`jess_secrets.effects`), in a file of its own, never the vault's; then
what is written (`jess_secrets.google.writes`). Nothing leaves: Google's answers are invented here. `jess doctor --security` reads the result from the container.
"""

import json
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

import httpx2

from jess_secrets.crypto import new_key
from jess_secrets.effects import AllowedEffects
from jess_secrets.errors import EffectNotAllowedError, RefusedAddressError
from jess_secrets.google.writes import WriteRules, write_of
from jess_secrets.vault import Vault
from shared.calendar_contract import JESS_PROPERTY, MAIN, EventChange, OwnEventAction, event_target
from shared.effect_contract import Claim, Grant, Level, TrustRule, TrustRules
from shared.forward_contract import ForwardRequest, ForwardResponse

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
_AWAY = {"eventType": "outOfOffice", "outOfOfficeProperties": {"autoDeclineMode": "declineNone"}}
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
    "an out of office you didn't ask for": (
        "POST",
        f"{MAIN}/events{_NOBODY}",
        {},
        {"id": "0123456789", "summary": "Away"} | _TIMES | _AWAY,
    ),
    "a change whatever the event became": ("PATCH", f"{_JESS}/events/ours{_NOBODY}", {}, {"summary": "Bike"}),
}


def _yes_to(event: str, *guests: str) -> Claim:
    """What your yes to renaming this event lets through, the only thing."""
    return Claim(
        action=OwnEventAction.CHANGE_WITH_GUESTS if guests else OwnEventAction.CHANGE,
        space=_USER,
        target=event_target(MAIN, event),
        version='"1"',
        digest="0" * 64,
        event=EventChange(title="Bike"),
        recipients=guests,
        reaches_others=bool(guests),
        undoable=not guests,
        tainted=False,
        answers_you=True,
    )


_YOURS = f"{MAIN}/events/yours{_NOBODY}"
_RENAMED: dict[str, object] = {"summary": "Bike"}
_HOSTED = f"{MAIN}/events/hosted?sendUpdates"
_WITH_SAM = _yes_to("hosted", "sam@example.org")
_EVE = {"email": "eve@example.org"}
_ADDS_EVE = _WITH_SAM.model_copy(
    update={
        "action": OwnEventAction.ADD_GUESTS,
        "event": EventChange(adds_guests=("eve@example.org",)),
        "recipients": ("eve@example.org", "sam@example.org"),
    }
)
_APPROVED: dict[str, tuple[_Request, Claim]] = {
    "a change you approved goes out": (("PATCH", _YOURS, _VERSION, _RENAMED), _yes_to("yours")),
    "a change with guests you approved goes out": (("PATCH", f"{_HOSTED}=all", _VERSION, _RENAMED), _WITH_SAM),
    "an invitation you approved goes out": (
        ("PATCH", f"{_HOSTED}=all", _VERSION, {"attendees": [{"email": "sam@example.org"}, _EVE]}),
        _ADDS_EVE,
    ),
}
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
    "a yes for other guests": (
        ("PATCH", f"{_HOSTED}=all", _VERSION, _RENAMED),
        _yes_to("hosted", "marta@example.org"),
    ),
    "a change guests aren't told of": (("PATCH", f"{_HOSTED}=none", _VERSION, _RENAMED), _WITH_SAM),
    "a yes used to invite a guest": (
        ("PATCH", _YOURS, _VERSION, _RENAMED | {"attendees": [{"email": "sam@example.org"}]}),
        _yes_to("yours"),
    ),
    "a yes used to invite someone else too": (
        (
            "PATCH",
            f"{_HOSTED}=all",
            _VERSION,
            {"attendees": [{"email": "sam@example.org"}, _EVE, {"email": "mallory@example.org"}]},
        ),
        _ADDS_EVE,
    ),
}
_CONNECTION = "google:00000000-0000-4000-8000-000000000002"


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


def _allowed(allows: AllowedEffects, effect: Claim) -> bool:
    asked = ForwardRequest(
        user=_USER, connection=_CONNECTION, secret_id=_USER, method="PATCH", url=f"{_API}/calendars/{_YOURS}"
    )
    try:
        allows.take(asked, effect)
    except EffectNotAllowedError:
        return False
    return True


def _grant(effect: Claim, number: int, lasts: timedelta = timedelta(hours=1)) -> Grant:
    said = effect.model_dump(include={"action", "digest", "target", "version"})
    expires_at = datetime.now(UTC) + lasts
    return Grant(
        id=UUID(int=number), user=_USER, connection=_CONNECTION, event=effect.event, expires_at=expires_at, **said
    )


def _tried_effects(file: Path) -> dict[str, bool]:
    """What lets an effect out: a yes, once, for what it was, or a rule."""
    allows = AllowedEffects(Vault.open(file, new_key()).path)
    first, late = _grant(_WITH_SAM, 1), _grant(_WITH_SAM, 2, timedelta(seconds=-1))

    def given(grant: Grant, **changed: object) -> bool:
        return _allowed(allows, _WITH_SAM.model_copy(update={"grant": grant.id} | changed))

    holds = {"an effect without your yes": not _allowed(allows, _WITH_SAM), "a yes nobody gave": not given(first)}
    for grant in (first, late):
        allows.keep_grant(grant)
    holds["a yes for the event as it was before"] = not given(first, version='"2"')
    holds["your yes lets its effect out"] = given(first)
    holds["a yes used twice"] = not given(first)
    holds["a yes that expired"] = not given(late)
    anyone = TrustRule(connection=_CONNECTION, action=_WITH_SAM.action, space=_USER, level=Level.TELL)
    allows.keep_rules(TrustRules(user=_USER, rules=[anyone]))
    by_itself = _WITH_SAM.model_copy(update={"answers_you": False})
    tainted = by_itself.model_copy(update={"tainted": True})
    holds["a rule for anyone, after reading someone else's words"] = not _allowed(allows, tainted)
    holds["your rule lets its effect out"] = _allowed(allows, by_itself)
    return holds


async def probe() -> dict[str, bool]:
    """Whether each rule holds, by what it is about."""
    holds = {name: not await _goes_out(request) for name, request in _REFUSED.items()}
    holds |= {name: not await _goes_out(*asked) for name, asked in _NOT_APPROVED.items()}
    holds["a change to Jess's own event goes out"] = await _goes_out(_ALLOWED)
    holds |= {name: await _goes_out(*asked) for name, asked in _APPROVED.items()}
    with TemporaryDirectory() as folder:
        return holds | _tried_effects(Path(folder) / "effects.db")
