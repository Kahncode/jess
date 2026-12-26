"""
Where the broker lets Jess write (tech §5.1, D39), whatever `jess` asks: the security tests of the write rules.

Its own calendar, and its own events in your main one, never with guests nor an email. Your own events, only as the effect
you allowed: `tests/test_own_event_writes.py`.
"""

import base64
import json
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from jess_secrets.crypto import new_key
from jess_secrets.errors import RefusedAddressError
from jess_secrets.google.probe import probe
from jess_secrets.vault import Vault
from shared.calendar_contract import UseCalendar, marker_of
from shared.sign_in_contract import SignedInAccount
from tests.fake_calendar import ME, event
from tests.fake_calendar_writes import entry
from tests.google_bench import USER, Bench

API = "https://www.googleapis.com/calendar/v3/calendars"
JESS, WORK = "jess1@group.calendar.google.com", "work1@group.calendar.google.com"
NOBODY = "?sendUpdates=none"
GUESTS = [{"email": "sam@example.org"}]
MARKED = {"extendedProperties": {"private": {"jess_item": str(uuid.uuid7())}}}
UNMARKED = {"extendedProperties": {"private": {"jess_item": None}}}
TIMES = {"start": {"dateTime": "2027-01-04T09:00:00Z"}, "end": {"dateTime": "2027-01-04T10:00:00Z"}}
# The version of each event the desk puts in a calendar, in their order
YOURS, OURS, INVITED = '"1"', '"2"', '"3"'
NEW = {"id": "0123456789abcdef", "summary": "Outline"} | TIMES | MARKED


@pytest.fixture
async def desk(tmp_path: Path) -> tuple[Bench, SignedInAccount]:
    """An account with the Jess calendar, another of its own, and events of each kind in all of them."""
    bench = Bench(Vault.open(tmp_path / "vault.db", new_key()))
    account = await bench.signed_in("1001")
    for each in (entry(JESS, "Jess", marker_of(USER)), entry(WORK, "Work")):
        bench.google.accounts["1001"].calendars.put(each["id"], each)
    when = ("2027-01-04T09:00:00Z", "2027-01-04T10:00:00Z")
    for calendar in (ME, JESS, WORK):
        bench.google.events.put(
            calendar,
            event("yours", *when),
            event("ours", *when, **MARKED),
            event("guests", *when, attendees=GUESTS, **MARKED),
        )
    return bench, account


async def send(
    desk: tuple[Bench, SignedInAccount],
    method: str,
    path: str,
    body: Any = None,  # noqa: ANN401
    etag: str | None = None,
    **headers: str,
) -> int:
    bench, account = desk
    content = body if isinstance(body, bytes) else b"" if body is None else json.dumps(body).encode()
    given = headers | ({"If-Match": etag} if etag else {})
    encoded = base64.b64encode(content)
    return await bench.send(account, method=method, url=f"{API}{path}", headers=given, body=encoded)


async def test_its_own_calendar_and_its_own_events_in_the_main_one_are_written(
    desk: tuple[Bench, SignedInAccount],
) -> None:
    jess = quote(JESS, safe="")
    assert await send(desk, "POST", f"/{jess}/events{NOBODY}", NEW) == 200
    assert await send(desk, "POST", f"/primary/events{NOBODY}", NEW) == 200
    assert await send(desk, "PATCH", f"/{jess}/events/yours{NOBODY}", TIMES, YOURS) == 200
    assert await send(desk, "PATCH", f"/{jess}/events/yours{NOBODY}", TIMES | UNMARKED, '"5"') == 200
    assert await send(desk, "DELETE", f"/primary/events/ours{NOBODY}", etag=OURS) == 204
    # An older version: refused before it leaves, as Google would
    sent = len(desk[0].google.writes.writes)
    assert await send(desk, "PATCH", f"/{jess}/events/ours{NOBODY}", TIMES, '"older"') == 412
    assert len(desk[0].google.writes.writes) == sent


_ONE = f"/{JESS}/events/ours{NOBODY}"


@pytest.mark.parametrize(
    ("method", "path", "body", "etag"),
    [
        # Any other calendar, your main one by its address included: only `primary` is checked as such
        ("POST", f"/{WORK}/events{NOBODY}", NEW, None),
        ("PATCH", f"/{WORK}/events/ours{NOBODY}", TIMES, OURS),
        ("DELETE", f"/{WORK}/events/ours{NOBODY}", None, OURS),
        ("POST", f"/{ME}/events{NOBODY}", NEW, None),
        ("POST", f"/unknown/events{NOBODY}", NEW, None),
        # Yours in the main one, or a new one without its item
        ("PATCH", f"/primary/events/yours{NOBODY}", TIMES, YOURS),
        ("PATCH", f"/primary/events/yours{NOBODY}", TIMES | MARKED, YOURS),
        ("DELETE", f"/primary/events/yours{NOBODY}", None, YOURS),
        ("POST", f"/primary/events{NOBODY}", {"id": "0123456789"} | TIMES, None),
        # Its mark taken off there, or a new one without it anywhere
        ("PATCH", f"/primary/events/ours{NOBODY}", TIMES | UNMARKED, OURS),
        ("PATCH", f"/primary/events/ours{NOBODY}", TIMES | {"extendedProperties": None}, OURS),
        ("POST", f"/{JESS}/events{NOBODY}", NEW | UNMARKED, None),
        # Guests: given, or there already
        ("POST", f"/{JESS}/events{NOBODY}", NEW | {"attendees": GUESTS}, None),
        ("PATCH", _ONE, {"attendees": GUESTS}, OURS),
        ("PATCH", _ONE, {"attendees": []}, OURS),
        ("PATCH", f"/{JESS}/events/guests{NOBODY}", TIMES, INVITED),
        ("DELETE", f"/primary/events/guests{NOBODY}", None, INVITED),
        # Emailed, or not said
        ("POST", f"/{JESS}/events", NEW, None),
        ("POST", f"/{JESS}/events?sendUpdates=all", NEW, None),
        ("POST", f"/{JESS}/events{NOBODY}&sendUpdates=all", NEW, None),
        ("POST", f"/{JESS}/events{NOBODY}&sendNotifications=true", NEW, None),
        ("DELETE", f"/{JESS}/events/ours", None, OURS),
        # Whatever version it is
        ("PATCH", _ONE, TIMES, None),
        ("DELETE", _ONE, None, "*"),
        ("DELETE", _ONE, None, f'{OURS}, "other"'),
        # Fields and requests Jess has no use for
        ("PATCH", _ONE, {"recurrence": ["RRULE:FREQ=DAILY"]}, OURS),
        ("PATCH", _ONE, {"status": "cancelled"}, OURS),
        ("PATCH", _ONE, {"extendedProperties": {"private": {"other": None}}}, OURS),
        ("PATCH", _ONE, b"not json", OURS),
        ("PUT", _ONE, NEW, OURS),
        ("POST", f"/{JESS}/events/ours/move?destination=primary", None, None),
        ("POST", f"/{JESS}/events/import", NEW, None),
        ("POST", f"/{JESS}/acl", {"role": "reader"}, None),
        ("PATCH", f"/{JESS}", {"summary": "Mine"}, None),
        ("DELETE", f"/{JESS}", None, None),
        ("POST", "", {"summary": "Jess", "description": "no mark", "timeZone": "UTC"}, None),
        ("POST", "", {"summary": "Jess", "description": marker_of(uuid.uuid7()), "timeZone": "UTC"}, None),
    ],
)
async def test_any_other_write_is_refused_and_never_leaves(
    desk: tuple[Bench, SignedInAccount],
    method: str,
    path: str,
    body: Any,  # noqa: ANN401
    etag: str | None,
) -> None:
    with pytest.raises(RefusedAddressError):
        await send(desk, method, path, body, etag)

    assert desk[0].google.writes.writes == []


async def test_what_leaves_is_what_was_checked(desk: tuple[Bench, SignedInAccount]) -> None:
    # A field given twice could be read one way here and another way there
    times = json.dumps(TIMES)[1:-1]
    twice = f'{{"summary": "first", "summary": "last", {times}}}'.encode()

    assert await send(desk, "PATCH", _ONE, twice, OURS) == 200

    (sent,) = desk[0].google.writes.writes
    assert dict(sent.url.params) == {"sendUpdates": "none"}
    assert sent.content.count(b"summary") == 1
    assert json.loads(sent.content) == {"summary": "last"} | TIMES
    with pytest.raises(RefusedAddressError):
        await send(desk, "PATCH", _ONE, TIMES, OURS, **{"X-HTTP-Method-Override": "DELETE"})


async def test_a_calendar_that_lost_its_mark_or_its_name_stays_the_jess_calendar(
    desk: tuple[Bench, SignedInAccount],
) -> None:
    await send(desk, "POST", f"/{JESS}/events{NOBODY}", NEW)
    desk[0].google.accounts["1001"].calendars.put(JESS, entry(JESS, "Blocks"))

    assert await send(desk, "PATCH", _ONE, TIMES, OURS) == 200


@pytest.mark.parametrize(
    ("listed", "taken"),
    [
        (entry(WORK, "Jess"), True),
        (entry(WORK, "Old", marker_of(uuid.uuid7())), True),
        (entry(WORK, "Work"), False),
        (entry(WORK, "Jess", role="writer"), False),
        (entry(WORK, "Jess") | {"primary": True}, False),
    ],
)
async def test_your_yes_is_taken_only_for_a_calendar_that_could_be_jesss(
    desk: tuple[Bench, SignedInAccount], listed: dict[str, Any], *, taken: bool
) -> None:
    bench, account = desk
    bench.google.accounts["1001"].calendars.put(WORK, listed)
    asked = UseCalendar(user=USER, connection=account.connection, secret_id=account.secret_id, calendar_id=WORK)

    if taken:
        await bench.broker.use_calendar(asked)
        assert await send(desk, "POST", f"/{WORK}/events{NOBODY}", NEW) == 200
        return
    with pytest.raises(RefusedAddressError):
        await bench.broker.use_calendar(asked)
    with pytest.raises(RefusedAddressError):
        await send(desk, "POST", f"/{WORK}/events{NOBODY}", NEW)


async def test_the_self_check_finds_every_rule_in_place() -> None:
    assert set((await probe()).values()) == {True}
