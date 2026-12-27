"""Who is invited to your own events (tech §5.1, D39): `secrets` writes the guest list you allowed, and no other."""

import base64
import json
from pathlib import Path
from typing import Any

import pytest

from jess_secrets.errors import EffectNotAllowedError, RefusedAddressError
from shared.calendar_contract import EventChange, OwnEventAction, event_target
from shared.effect_contract import Claim, Level, TrustRule, TrustRules
from tests.own_event_writes_desk import (
    API,
    EVERYBODY,
    ME,
    MOVED,
    NOBODY,
    SAM,
    SPACE,
    TIMES,
    USER,
    WITH_GUESTS,
    Desk,
    writes_desk,
)


@pytest.fixture
async def desk(tmp_path: Path) -> Desk:
    return await writes_desk(tmp_path)


EVE = "eve@example.org"
ADD, REMOVE, INVITE = OwnEventAction.ADD_GUESTS, OwnEventAction.REMOVE_GUESTS, OwnEventAction.CREATE_WITH_GUESTS


async def _guests(desk: Desk, claim: Claim, *sent: dict[str, Any], said: str = EVERYBODY) -> int:
    return await desk.send("PATCH", "review", claim, {"attendees": list(sent)}, said=said)


def _adding(desk: Desk, **given: Any) -> Claim:  # noqa: ANN401
    """Eve, beside Sam."""
    says: dict[str, Any] = {"action": ADD, "event": EventChange(adds_guests=(EVE,)), "recipients": (EVE, SAM)}
    says |= {"reaches_others": True, "undoable": False}
    return desk.claim("review", **(says | given))


ME_THERE, SAM_THERE, EVE_NEW = {"email": ME}, {"email": "Sam@example.org"}, {"email": EVE}


async def test_a_yes_changes_the_guest_list_as_it_says(desk: Desk) -> None:
    assert await _guests(desk, await desk.yes(_adding(desk)), ME_THERE, SAM_THERE, EVE_NEW) == 200
    gone = _adding(desk, action=REMOVE, event=EventChange(removes_guests=(SAM,)))
    assert await _guests(desk, await desk.yes(gone), ME_THERE, EVE_NEW) == 200

    assert [each["email"] for each in desk.bench.google.events.kept(ME)["review"]["attendees"]] == [ME, EVE]


OTHER_LISTS: dict[str, tuple[tuple[dict[str, Any], ...], dict[str, Any], str]] = {
    "one more than you allowed": ((ME_THERE, SAM_THERE, EVE_NEW, {"email": "mallory@example.org"}), {}, EVERYBODY),
    "someone else": ((ME_THERE, SAM_THERE, {"email": "mallory@example.org"}), {}, EVERYBODY),
    "one left out": ((ME_THERE, EVE_NEW), {}, EVERYBODY),
    "you left out": ((SAM_THERE, EVE_NEW), {}, EVERYBODY),
    "nobody added": ((ME_THERE, SAM_THERE), {}, EVERYBODY),
    "an answer given for a guest": ((ME_THERE, SAM_THERE | {"responseStatus": "accepted"}, EVE_NEW), {}, EVERYBODY),
    "more than an address of a new one": ((ME_THERE, SAM_THERE, EVE_NEW | {"optional": True}), {}, EVERYBODY),
    "one there who isn't mentioned": ((ME_THERE, SAM_THERE, EVE_NEW), {"recipients": (EVE,)}, EVERYBODY),
    "nobody told": ((ME_THERE, SAM_THERE, EVE_NEW), {}, NOBODY),
    "a yes to remove them": ((ME_THERE, SAM_THERE, EVE_NEW), {"action": REMOVE}, EVERYBODY),
    "a yes to another change": ((ME_THERE, SAM_THERE, EVE_NEW), {"action": WITH_GUESTS, "event": MOVED}, EVERYBODY),
}


@pytest.mark.parametrize("why", OTHER_LISTS)
async def test_a_guest_list_that_differs_from_your_yes_never_leaves(desk: Desk, why: str) -> None:
    sent, claimed, said = OTHER_LISTS[why]
    with pytest.raises(RefusedAddressError):
        await _guests(desk, await desk.yes(_adding(desk, **claimed)), *sent, said=said)

    assert desk.sent == 0


async def test_a_move_never_clears_the_guest_list(desk: Desk) -> None:
    claim = await desk.yes(_adding(desk, action=WITH_GUESTS, event=MOVED, recipients=(SAM,)))
    with pytest.raises(RefusedAddressError):
        await desk.send("PATCH", "review", claim, TIMES | {"attendees": None}, said=EVERYBODY)

    assert desk.sent == 0


async def test_a_grant_for_one_guest_isnt_one_for_another(desk: Desk) -> None:
    given = await desk.yes(_adding(desk), event=EventChange(adds_guests=("mallory@example.org",)))
    with pytest.raises(EffectNotAllowedError):
        await _guests(desk, given, ME_THERE, SAM_THERE, EVE_NEW)

    assert desk.sent == 0


async def test_a_rule_for_one_guest_doesnt_cover_another_beside_them(desk: Desk) -> None:
    given = {"connection": desk.account.connection, "action": ADD, "space": SPACE, "level": Level.TELL}
    await desk.bench.broker.keep_rules(TrustRules(user=USER, rules=[TrustRule(**given, recipient=EVE)]))
    with pytest.raises(EffectNotAllowedError):
        await _guests(desk, _adding(desk), ME_THERE, SAM_THERE, EVE_NEW)
    both = [TrustRule(**given, recipient=each) for each in (EVE, SAM)]
    await desk.bench.broker.keep_rules(TrustRules(user=USER, rules=both))

    assert await _guests(desk, _adding(desk), ME_THERE, SAM_THERE, EVE_NEW) == 200


async def _create(desk: Desk, claim: Claim, *invited: str) -> int:
    body = {"id": "0123456789", "summary": "Review", "attendees": [{"email": each} for each in invited]} | TIMES
    given = {"method": "POST", "url": f"{API}/primary/events?{EVERYBODY}", "headers": {}}
    return await desk.bench.send(
        desk.account, **given, body=base64.b64encode(json.dumps(body).encode()), effect=await desk.yes(claim)
    )


async def test_a_new_event_invites_those_you_allowed_and_nobody_else(desk: Desk) -> None:
    says = MOVED.model_copy(update={"title": "Review", "adds_guests": (EVE,)})
    given = {"action": INVITE, "target": event_target("primary", None, MOVED.starts), "version": None, "event": says}
    claim = desk.claim("dentist", **given, recipients=(EVE,), reaches_others=True, undoable=False)
    with pytest.raises(RefusedAddressError):
        await _create(desk, claim, EVE, SAM)
    with pytest.raises(RefusedAddressError):
        await _create(desk, claim)
    assert desk.sent == 0

    assert await _create(desk, claim, EVE) == 200
