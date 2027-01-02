"""Your own events (tech §5.1, D119): `secrets` changes one only as you allowed, whatever `jess` says of the request."""

import base64
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from jess_secrets.errors import EffectNotAllowedError, RefusedAddressError
from shared.calendar_contract import EventChange, EventTime, OwnEventAction, event_target
from shared.effect_contract import Claim, Level, TrustRule, TrustRules
from tests.own_event_writes_desk import (
    API,
    END,
    EVERYBODY,
    MOVE,
    NOBODY,
    SAM,
    SHARED,
    SPACE,
    START,
    TIMES,
    USER,
    WITH_GUESTS,
    WORK,
    Desk,
    writes_desk,
)


@pytest.fixture
async def desk(tmp_path: Path) -> Desk:
    return await writes_desk(tmp_path)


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


async def test_a_yes_to_move_an_event_writes_no_guest_list(desk: Desk) -> None:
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


DECLINES_NOBODY = {"eventType": "outOfOffice", "outOfOfficeProperties": {"autoDeclineMode": "declineNone"}}
ON_DAYS = {"start": {"date": "2027-01-04"}, "end": {"date": "2027-01-05"}}
OFF = EventChange(title="Away", starts=EventTime(at=START), ends=EventTime(at=END), out_of_office=True)
NOT_ASKED: dict[str, tuple[str, dict[str, Any], dict[str, Any]]] = {
    "declining your meetings": (
        "primary",
        {"outOfOfficeProperties": {"autoDeclineMode": "declineAllConflictingInvitations"}},
        {},
    ),
    "not saying that it declines nobody": ("primary", {"outOfOfficeProperties": None}, {}),
    "on whole days": ("primary", ON_DAYS, {}),
    "with a guest": ("primary", {"attendees": [{"email": SAM}]}, {}),
    "in another calendar": (WORK, {}, {}),
    "of another kind": ("primary", {"eventType": "focusTime"}, {}),
    "under a yes to an ordinary event": ("primary", {}, {"action": OwnEventAction.CREATE}),
}


def away(desk: Desk, calendar: str, **given: Any) -> Claim:  # noqa: ANN401
    target = event_target(calendar, None, OFF.starts)
    said = {"action": OwnEventAction.CREATE_TIME_OFF, "target": target, "version": None, "event": OFF}
    return desk.claim("dentist", **said | given)


async def create(desk: Desk, calendar: str, claim: Claim | None, **more: Any) -> int:  # noqa: ANN401
    body = {"id": "0123456789", "summary": "Away"} | TIMES | DECLINES_NOBODY | more
    url, content = f"{API}/{calendar}/events?{NOBODY}", base64.b64encode(json.dumps(body).encode())
    return await desk.bench.send(desk.account, method="POST", url=url, headers={}, body=content, effect=claim)


async def test_an_out_of_office_is_yours_alone_and_declines_nobody(desk: Desk) -> None:
    desk.bench.google.accounts["1001"].for_work = True
    assert await create(desk, "primary", await desk.yes(away(desk, "primary"))) == 200
    with pytest.raises(RefusedAddressError):
        await create(desk, "primary", None, id="1234567890")
    assert desk.sent == 1


@pytest.mark.parametrize("why", NOT_ASKED)
async def test_no_other_out_of_office_leaves(desk: Desk, why: str) -> None:
    desk.bench.google.accounts["1001"].for_work = True
    calendar, more, claimed = NOT_ASKED[why]
    # Even with a yes to exactly what was claimed
    with pytest.raises(RefusedAddressError):
        await create(desk, calendar, await desk.yes(away(desk, calendar, **claimed)), **more)
    assert desk.sent == 0
