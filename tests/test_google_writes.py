"""
Where the broker lets Jess write (tech §5.1, D39), whatever `jess` asks: the security tests of the write rules.

Its own calendar, and its own events in your main one. Never guests, and never an email.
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
NEW = {"id": "0123456789abcdef", "summary": "Outline"} | TIMES | MARKED


@pytest.fixture
async def desk(tmp_path: Path) -> tuple[Bench, SignedInAccount]:
    """An account with the Jess calendar, another of its own, and events of each kind in all of them."""
    bench = Bench(Vault.open(tmp_path / "vault.db", new_key()))
    account = await bench.signed_in("1001")
    bench.google.writes.calendars |= {JESS: entry(JESS, "Jess", marker_of(USER)), WORK: entry(WORK, "Work")}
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
    assert await send(desk, "PATCH", f"/{jess}/events/yours{NOBODY}", TIMES, '"yours"') == 200
    assert await send(desk, "PATCH", f"/{jess}/events/yours{NOBODY}", TIMES | UNMARKED, '"v3"') == 200
    assert await send(desk, "DELETE", f"/primary/events/ours{NOBODY}", etag='"ours"') == 204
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
        ("PATCH", f"/{WORK}/events/ours{NOBODY}", TIMES, '"ours"'),
        ("DELETE", f"/{WORK}/events/ours{NOBODY}", None, '"ours"'),
        ("POST", f"/{ME}/events{NOBODY}", NEW, None),
        ("POST", f"/unknown/events{NOBODY}", NEW, None),
        # Yours in the main one, or a new one without its item
        ("PATCH", f"/primary/events/yours{NOBODY}", TIMES, '"yours"'),
        ("PATCH", f"/primary/events/yours{NOBODY}", TIMES | MARKED, '"yours"'),
        ("DELETE", f"/primary/events/yours{NOBODY}", None, '"yours"'),
        ("POST", f"/primary/events{NOBODY}", {"id": "0123456789"} | TIMES, None),
        # Its mark taken off there, or a new one without it anywhere
        ("PATCH", f"/primary/events/ours{NOBODY}", TIMES | UNMARKED, '"ours"'),
        ("PATCH", f"/primary/events/ours{NOBODY}", TIMES | {"extendedProperties": None}, '"ours"'),
        ("POST", f"/{JESS}/events{NOBODY}", NEW | UNMARKED, None),
        # Guests: given, or there already
        ("POST", f"/{JESS}/events{NOBODY}", NEW | {"attendees": GUESTS}, None),
        ("PATCH", _ONE, {"attendees": GUESTS}, '"ours"'),
        ("PATCH", _ONE, {"attendees": []}, '"ours"'),
        ("PATCH", f"/{JESS}/events/guests{NOBODY}", TIMES, '"guests"'),
        ("DELETE", f"/primary/events/guests{NOBODY}", None, '"guests"'),
        # Emailed, or not said
        ("POST", f"/{JESS}/events", NEW, None),
        ("POST", f"/{JESS}/events?sendUpdates=all", NEW, None),
        ("POST", f"/{JESS}/events{NOBODY}&sendUpdates=all", NEW, None),
        ("POST", f"/{JESS}/events{NOBODY}&sendNotifications=true", NEW, None),
        ("DELETE", f"/{JESS}/events/ours", None, '"ours"'),
        # Whatever version it is
        ("PATCH", _ONE, TIMES, None),
        ("DELETE", _ONE, None, "*"),
        ("DELETE", _ONE, None, '"ours", "other"'),
        # Fields and requests Jess has no use for
        ("PATCH", _ONE, {"recurrence": ["RRULE:FREQ=DAILY"]}, '"ours"'),
        ("PATCH", _ONE, {"status": "cancelled"}, '"ours"'),
        ("PATCH", _ONE, {"extendedProperties": {"private": {"other": None}}}, '"ours"'),
        ("PATCH", _ONE, b"not json", '"ours"'),
        ("PUT", _ONE, NEW, '"ours"'),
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

    assert await send(desk, "PATCH", _ONE, twice, '"ours"') == 200

    (sent,) = desk[0].google.writes.writes
    assert sent.content.count(b"summary") == 1
    assert json.loads(sent.content) == {"summary": "last"} | TIMES
    with pytest.raises(RefusedAddressError):
        await send(desk, "PATCH", _ONE, TIMES, '"ours"', **{"X-HTTP-Method-Override": "DELETE"})


async def test_a_calendar_that_lost_its_mark_or_its_name_stays_the_jess_calendar(
    desk: tuple[Bench, SignedInAccount],
) -> None:
    await send(desk, "POST", f"/{JESS}/events{NOBODY}", NEW)
    desk[0].google.writes.calendars[JESS] |= {"summary": "Blocks", "description": ""}

    assert await send(desk, "PATCH", _ONE, TIMES, '"ours"') == 200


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
    bench.google.writes.calendars[WORK] = listed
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
