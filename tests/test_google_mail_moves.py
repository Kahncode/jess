"""What the broker of `secrets` lets out to Gmail to move emails (tech §1.5, D141): the very change you allowed."""

import base64
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid7

import pytest

from jess_secrets.crypto import new_key
from jess_secrets.errors import EffectNotAllowedError, RefusedAddressError
from jess_secrets.vault import Vault
from shared.effect_contract import Claim, Grant, Level, TrustRule, TrustRules
from shared.mail_contract import MailAction, MailChange
from shared.sign_in_contract import MailChoice, SignedInAccount
from tests.google_bench import USER, Bench

SPACE = uuid7()
URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/batchModify"
ARCHIVE = MailChange(ids=("18f1", "18f2"), remove=("INBOX",))
LABEL = MailChange(ids=("18f1",), add=("Label_9",))
BACK = ARCHIVE.reversed(ARCHIVE.ids)


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    choice = MailChoice(on=True, send=True, organize=True)
    return Bench(Vault.open(tmp_path / "vault.db", new_key()), choice=choice)


@pytest.fixture
async def account(bench: Bench) -> SignedInAccount:
    account = await bench.signed_in("1001")
    bench.google.requests.clear()
    return account


async def organize(  # noqa: PLR0913 - what a request is made of
    bench: Bench,
    account: SignedInAccount,
    sent: MailChange,
    action: MailAction,
    *,
    claimed: MailChange | None = None,
    granted: MailChange | None = None,
    **lie: Any,  # noqa: ANN401
) -> int:
    """The request `sent`, for an effect that says `claimed`, with your yes to `granted`: all the same unless told."""
    claimed = claimed or sent
    same = {"action": action, "target": claimed.target, "version": None, "digest": "0" * 64}
    grant = Grant.model_validate(
        same
        | {"id": uuid7(), "user": USER, "connection": account.connection, "mail": granted or claimed}
        | {"expires_at": datetime.now(UTC) + timedelta(hours=1)}
    )
    await bench.broker.keep_grant(grant)
    asked = {"space": SPACE, "reaches_others": False, "undoable": True, "tainted": True, "answers_you": False}
    claim = Claim.model_validate(same | asked | {"mail": claimed, "grant": grant.id} | lie)
    content = {"ids": list(sent.ids), "addLabelIds": list(sent.add), "removeLabelIds": list(sent.remove)}
    return await bench.send(
        account, method="POST", url=URL, body=base64.b64encode(json.dumps(content).encode()), effect=claim
    )


@pytest.mark.parametrize(
    ("change", "action"),
    [
        (ARCHIVE, MailAction.ARCHIVE),
        (BACK, MailAction.PUT_BACK),
        # Fewer than you said yes to: one was left out since
        (ARCHIVE.model_copy(update={"ids": ("18f2",)}), MailAction.ARCHIVE),
    ],
)
async def test_emails_move_with_your_yes(
    bench: Bench, account: SignedInAccount, change: MailChange, action: MailAction
) -> None:
    whole = ARCHIVE if action is MailAction.ARCHIVE else BACK
    assert await organize(bench, account, change, action, claimed=whole) == 204


@pytest.mark.parametrize(
    ("sent", "action", "given"),
    [
        # More emails than you said yes to, or another change to them
        (ARCHIVE, MailAction.ARCHIVE, {"claimed": MailChange(ids=("18f1",), remove=("INBOX",))}),
        (ARCHIVE, MailAction.ARCHIVE, {"granted": MailChange(ids=("18f1",), remove=("INBOX",))}),
        (LABEL, MailAction.LABEL, {"claimed": MailChange(ids=("18f1",), add=("Label_8",))}),
        (MailChange.model_construct(ids=(), add=(), remove=("INBOX",)), MailAction.ARCHIVE, {"claimed": ARCHIVE}),
        (ARCHIVE, MailAction.ARCHIVE, {"mail": None}),
        (ARCHIVE, MailAction.ARCHIVE, {"target": "another"}),
        # What one action allows, another doesn't
        (LABEL, MailAction.ARCHIVE, {}),
        (ARCHIVE, MailAction.LABEL, {}),
        (BACK, MailAction.ARCHIVE, {}),
        (BACK, MailAction.LABEL, {}),
        (ARCHIVE, MailAction.PUT_BACK, {}),
        # Without your yes, and with no rule
        (ARCHIVE, MailAction.ARCHIVE, {"grant": None}),
        (BACK, MailAction.PUT_BACK, {"grant": None}),
        # Never the trash, whoever says yes
        *(
            (MailChange.model_construct(ids=("18f1",), add=(place,), remove=()), action, {"claimed": LABEL})
            for place in ("TRASH", "SPAM", "STARRED")
            for action in (MailAction.LABEL, MailAction.PUT_BACK)
        ),
    ],
)
async def test_only_the_very_change_you_allowed_goes_out(
    bench: Bench, account: SignedInAccount, sent: MailChange, action: MailAction, given: dict[str, Any]
) -> None:
    with pytest.raises((EffectNotAllowedError, RefusedAddressError)):
        await organize(bench, account, sent, action, **given)

    assert bench.google.requests == []


async def test_a_rule_lets_only_its_action_go_and_a_sign_in_without_the_permission_nothing(bench: Bench) -> None:
    account = await bench.signed_in("1001")
    rule = TrustRule(connection=account.connection, action=MailAction.ARCHIVE, space=SPACE, level=Level.TELL)
    await bench.broker.keep_rules(TrustRules(user=USER, rules=[rule]))

    assert await organize(bench, account, ARCHIVE, MailAction.ARCHIVE, grant=None) == 204
    with pytest.raises(EffectNotAllowedError):
        await organize(bench, account, LABEL, MailAction.LABEL, grant=None)

    bench.choice = MailChoice(on=True, send=True)
    without = await bench.signed_in("1002")
    with pytest.raises(RefusedAddressError):
        await organize(bench, without, ARCHIVE, MailAction.ARCHIVE)


def test_a_change_names_only_the_inbox_or_a_label_of_yours() -> None:
    for place in ("TRASH", "SPAM", "UNREAD", "Label_1 TRASH"):
        with pytest.raises(ValueError, match="pattern"):
            MailChange(ids=("18f1",), add=(place,))
