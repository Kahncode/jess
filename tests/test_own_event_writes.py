"""Your own events (tech §5.1, D119): `secrets` changes one only as you allowed, whatever `jess` says of the request."""

import base64
import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from jess_secrets.crypto import new_key
from jess_secrets.errors import EffectNotAllowedError, RefusedAddressError
from jess_secrets.vault import Vault
from shared.calendar_contract import EventChange, EventTime, OwnEventAction, event_target
from shared.effect_contract import Claim, Grant, Level, TrustRule, TrustRules
from shared.sign_in_contract import SignedInAccount
from tests.fake_calendar import ME, SAM, event
from tests.fake_calendar_writes import entry
from tests.google_bench import USER, Bench

API = "https://www.googleapis.com/calendar/v3/calendars"
WORK, SHARED = "work1@group.calendar.google.com", "shared1@group.calendar.google.com"
SPACE = uuid.uuid7()
START, END = datetime(2027, 1, 4, 16, tzinfo=UTC), datetime(2027, 1, 4, 17, tzinfo=UTC)
TIMES = {"start": {"dateTime": "2027-01-04T16:00:00Z"}, "end": {"dateTime": "2027-01-04T17:00:00Z"}}
MOVED = EventChange(starts=EventTime(at=START), ends=EventTime(at=END))
NOBODY, EVERYBODY = "sendUpdates=none", "sendUpdates=all"
MOVE, WITH_GUESTS = OwnEventAction.MOVE, OwnEventAction.MOVE_WITH_GUESTS


@dataclass
class Desk:
    bench: Bench
    account: SignedInAccount

    def version(self, event_id: str, calendar: str = ME) -> str:
        return self.bench.google.events.kept(calendar)[event_id]["etag"]

    def claim(self, event_id: str, calendar: str = "primary", **given: Any) -> Claim:  # noqa: ANN401
        """A move of this event, for a run that answers you."""
        says = {
            "action": MOVE,
            "space": SPACE,
            "target": event_target(calendar, event_id),
            "version": self.version(event_id, ME if calendar == "primary" else calendar),
            "digest": "0" * 64,
            "event": MOVED,
            "reaches_others": False,
            "undoable": True,
            "tainted": False,
            "answers_you": False,
        }
        return Claim.model_validate(says | given)

    async def yes(self, claim: Claim, **other: Any) -> Claim:  # noqa: ANN401
        """The same claim, with a grant for it, or for something other."""
        now = datetime.now(UTC)
        same = {name: getattr(claim, name) for name in ("action", "digest", "target", "version", "event")}
        grant = Grant.model_validate(
            {"id": uuid.uuid7(), "user": USER, "connection": self.account.connection}
            | same
            | {"expires_at": now + timedelta(hours=1)}
            | other
        )
        await self.bench.broker.keep_grant(grant)
        return claim.model_copy(update={"grant": grant.id})

    async def move(self, event_id: str, claim: Claim | None, calendar: str = "primary", said: str = NOBODY) -> int:
        return await self.send("PATCH", event_id, claim, TIMES, calendar=calendar, said=said)

    async def send(  # noqa: PLR0913 - a request's parts
        self,
        method: str,
        event_id: str,
        claim: Claim | None,
        body: dict[str, Any] | None = None,
        *,
        calendar: str = "primary",
        said: str = NOBODY,
    ) -> int:
        etag = self.version(event_id, ME if calendar == "primary" else calendar)
        given = {
            "method": method,
            "url": f"{API}/{calendar}/events/{event_id}?{said}",
            "headers": {"If-Match": etag},
            "body": base64.b64encode(json.dumps(body).encode() if body else b""),
        }
        return await self.bench.send(self.account, **given, effect=claim)

    @property
    def sent(self) -> int:
        return len(self.bench.google.writes.writes)


@pytest.fixture
async def desk(tmp_path: Path) -> Desk:
    bench = Bench(Vault.open(tmp_path / "vault.db", new_key()))
    account = await bench.signed_in("1001")
    calendars = bench.google.accounts["1001"].calendars
    calendars.put(WORK, entry(WORK, "Work"))
    calendars.put(SHARED, entry(SHARED, "Team", role="writer"))
    when = ("2027-01-04T09:00:00Z", "2027-01-04T10:00:00Z")
    guests = [{"email": ME}, {"email": "Sam@example.org"}]
    others = {"email": SAM}
    bench.google.events.put(
        ME,
        event("dentist", *when),
        event("other", *when),
        event("review", *when, attendees=guests),
        event("theirs", *when, organizer=others, creator=others),
        event("blurred", *when, attendees=guests[:1], attendeesOmitted=True),
    )
    for calendar in (WORK, SHARED):
        bench.google.events.put(calendar, event("dentist", *when, organizer={"email": calendar}))
    return Desk(bench, account)


async def test_a_yes_moves_this_event_once_and_emails_only_its_guests(desk: Desk) -> None:
    yes = await desk.yes(desk.claim("dentist"))
    assert await desk.move("dentist", yes) == 200
    with pytest.raises(EffectNotAllowedError):
        await desk.move("dentist", yes)

    guests = await desk.yes(desk.claim("review", action=WITH_GUESTS, recipients=(SAM,), reaches_others=True))
    assert await desk.move("review", guests, said=EVERYBODY) == 200
    elsewhere = await desk.yes(desk.claim("dentist", WORK))
    assert await desk.move("dentist", elsewhere, WORK) == 200
    assert [str(each.url.query, "ascii") for each in desk.bench.google.writes.writes] == [NOBODY, EVERYBODY, NOBODY]


async def test_a_rule_covers_its_action_and_no_other(desk: Desk) -> None:
    rule = TrustRule(connection=desk.account.connection, action=MOVE, space=SPACE, level=Level.TELL)
    await desk.bench.broker.keep_rules(TrustRules(user=USER, rules=[rule]))

    assert await desk.move("dentist", desk.claim("dentist")) == 200
    # Named a move, it deletes; or it moves an event with guests, whom nobody mentioned
    lie = desk.claim("other", event=EventChange(deletes=True))
    with pytest.raises(RefusedAddressError):
        await desk.send("DELETE", "other", lie)
    with pytest.raises(RefusedAddressError):
        await desk.move("review", desk.claim("review"))
    assert desk.sent == 1


REFUSED: dict[str, tuple[str, str, str, Callable[[Desk], Claim | None]]] = {
    "nothing allows it": ("dentist", "primary", NOBODY, lambda _: None),
    "for another event": ("dentist", "primary", NOBODY, lambda desk: desk.claim("other")),
    "for another version": ("dentist", "primary", NOBODY, lambda desk: desk.claim("dentist", version='"old"')),
    "for another time": (
        "dentist",
        "primary",
        NOBODY,
        lambda desk: desk.claim("dentist", event=EventChange(starts=EventTime(at=END), ends=EventTime(at=END))),
    ),
    "someone else organises it": ("theirs", "primary", NOBODY, lambda desk: desk.claim("theirs")),
    "a calendar you don't own": ("dentist", SHARED, NOBODY, lambda desk: desk.claim("dentist", SHARED)),
    "guests nobody mentioned": ("review", "primary", NOBODY, lambda desk: desk.claim("review")),
    "another guest than those there": (
        "review",
        "primary",
        EVERYBODY,
        lambda desk: desk.claim("review", action=WITH_GUESTS, recipients=("eve@example.org",), reaches_others=True),
    ),
    "guests who aren't told": (
        "review",
        "primary",
        NOBODY,
        lambda desk: desk.claim("review", action=WITH_GUESTS, recipients=(SAM,), reaches_others=True),
    ),
    "guests Google doesn't name": ("blurred", "primary", NOBODY, lambda desk: desk.claim("blurred")),
    "an email with no guest": ("dentist", "primary", EVERYBODY, lambda desk: desk.claim("dentist")),
}


@pytest.mark.parametrize("why", REFUSED)
async def test_a_write_that_isnt_what_you_allowed_never_leaves(desk: Desk, why: str) -> None:
    event_id, calendar, said, claimed = REFUSED[why]
    claim = claimed(desk)
    # Even with a yes to exactly what was claimed
    with pytest.raises(RefusedAddressError):
        await desk.move(event_id, await desk.yes(claim) if claim else None, calendar, said)

    assert desk.sent == 0


async def test_a_yes_for_another_change_isnt_one_for_this(desk: Desk) -> None:
    with pytest.raises(EffectNotAllowedError):
        await desk.move("dentist", await desk.yes(desk.claim("dentist"), event=EventChange(title="Dentist")))

    assert desk.sent == 0


async def test_a_guest_list_is_never_written(desk: Desk) -> None:
    claim = await desk.yes(desk.claim("dentist"))
    with pytest.raises(RefusedAddressError):
        await desk.send("PATCH", "dentist", claim, TIMES | {"attendees": [{"email": SAM}]})

    assert desk.sent == 0


async def test_an_undo_needs_a_grant_of_its_own(desk: Desk) -> None:
    claim = desk.claim("dentist", action=OwnEventAction.PUT_BACK)
    rule = TrustRule(connection=desk.account.connection, action=OwnEventAction.PUT_BACK, space=SPACE, level=Level.TELL)
    await desk.bench.broker.keep_rules(TrustRules(user=USER, rules=[rule]))

    with pytest.raises(RefusedAddressError):
        await desk.move("dentist", claim)
    assert await desk.move("dentist", await desk.yes(claim)) == 200
