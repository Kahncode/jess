"""Your own events (tech §5.1, D119): `secrets` changes one only as you allowed, whatever `jess` says of the request."""

from collections.abc import Callable
from pathlib import Path

import pytest

from jess_secrets.errors import EffectNotAllowedError, RefusedAddressError
from shared.calendar_contract import EventChange, EventTime, OwnEventAction
from shared.effect_contract import Claim, Level, TrustRule, TrustRules
from tests.own_event_writes_desk import (
    END,
    EVERYBODY,
    MOVE,
    NOBODY,
    SAM,
    SHARED,
    SPACE,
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
