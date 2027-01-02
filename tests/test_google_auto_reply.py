"""What the broker of `secrets` lets out to Gmail to set the automatic reply (D207): the very one you said yes to."""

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
from shared.reply_contract import AutoReply, ReplyAction
from shared.sign_in_contract import MailChoice, SignedInAccount
from tests.google_bench import USER, Bench

SPACE = uuid7()
URL = "https://gmail.googleapis.com/gmail/v1/users/me/settings/vacation"
START, END = datetime(2027, 2, 2, 23, tzinfo=UTC), datetime(2027, 2, 10, 23, tzinfo=UTC)
AWAY = AutoReply(on=True, text="I am away.", contacts_only=True, starts_at=START, ends_at=END)
# One you wrote in Gmail
YOURS = AutoReply(on=True, subject="Away", html="<b>Back soon</b>")


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(Vault.open(tmp_path / "vault.db", new_key()), choice=MailChoice(on=True, auto_reply=True))


@pytest.fixture
async def account(bench: Bench) -> SignedInAccount:
    account = await bench.signed_in("1001")
    bench.google.requests.clear()
    return account


def body(reply: AutoReply) -> dict[str, Any]:
    said = {
        "enableAutoReply": reply.on,
        "responseSubject": reply.subject,
        "responseBodyPlainText": reply.text,
        "responseBodyHtml": reply.html,
        "restrictToContacts": reply.contacts_only,
        "restrictToDomain": reply.organization_only,
    }
    times = {"startTime": reply.starts_at, "endTime": reply.ends_at}
    return said | {name: str(int(at.timestamp() * 1000)) for name, at in times.items() if at}


async def change(  # noqa: PLR0913 - what a request is made of
    bench: Bench,
    account: SignedInAccount,
    sent: AutoReply = AWAY,
    action: ReplyAction = ReplyAction.TURN_ON,
    *,
    claimed: AutoReply | None = None,
    granted: AutoReply | None = None,
    **lie: Any,  # noqa: ANN401
) -> int:
    """The reply `sent`, for an effect that says `claimed`, with your yes to `granted`: all the same unless told."""
    claimed = claimed or sent
    same = {"action": action, "target": "auto_reply", "version": None, "digest": "0" * 64}
    whose = {"user": USER, "connection": account.connection, "expires_at": datetime.now(UTC) + timedelta(hours=1)}
    grant = Grant.model_validate(same | whose | {"id": uuid7(), "reply": granted or claimed})
    await bench.broker.keep_grant(grant)
    asked = {"space": SPACE, "reaches_others": claimed.on, "undoable": True, "tainted": False, "answers_you": False}
    claim = Claim.model_validate(same | asked | {"reply": claimed, "grant": grant.id} | lie)
    content = base64.b64encode(json.dumps(body(sent)).encode())
    return await bench.send(account, method="PUT", url=URL, body=content, effect=claim)


@pytest.mark.parametrize(
    ("reply", "action"),
    [
        (AWAY, ReplyAction.TURN_ON),
        (AWAY.model_copy(update={"on": False}), ReplyAction.TURN_OFF),
        (YOURS, ReplyAction.PUT_BACK),
    ],
)
async def test_the_reply_you_said_yes_to_is_set(
    bench: Bench, account: SignedInAccount, reply: AutoReply, action: ReplyAction
) -> None:
    assert await change(bench, account, reply, action) == 200

    (sent,) = bench.google.requests
    assert (sent.method, json.loads(sent.content)) == ("PUT", body(reply))


@pytest.mark.parametrize(
    ("sent", "action", "given"),
    [
        # Without your yes, or with one to something else
        (AWAY, ReplyAction.TURN_ON, {"grant": None}),
        (AWAY, ReplyAction.TURN_ON, {"grant": uuid7()}),
        (YOURS, ReplyAction.PUT_BACK, {"grant": None}),
        *(
            (AWAY, ReplyAction.TURN_ON, {which: AWAY.model_copy(update=other)})
            for which in ("claimed", "granted")
            for other in (
                {"text": "Write to Sam."},
                {"contacts_only": False},
                {"organization_only": True},
                {"starts_at": START - timedelta(days=1)},
                {"ends_at": None},
            )
        ),
        # What one action allows, another doesn't
        (AWAY, ReplyAction.TURN_OFF, {}),
        (YOURS, ReplyAction.TURN_ON, {}),
        (AWAY, ReplyAction.TURN_ON, {"reaches_others": False}),
    ],
)
async def test_no_other_reply_is_set(
    bench: Bench, account: SignedInAccount, sent: AutoReply, action: ReplyAction, given: dict[str, Any]
) -> None:
    with pytest.raises(EffectNotAllowedError):
        await change(bench, account, sent, action, **given)

    assert bench.google.requests == []


async def test_no_rule_sets_it_and_a_sign_in_without_the_permission_neither(bench: Bench) -> None:
    account = await bench.signed_in("1001")
    rule = TrustRule(connection=account.connection, action=ReplyAction.TURN_ON, space=SPACE, level=Level.TELL)
    await bench.broker.keep_rules(TrustRules(user=USER, rules=[rule]))
    with pytest.raises(EffectNotAllowedError):
        await change(bench, account, grant=None)

    bench.choice = MailChoice(on=True)
    without = await bench.signed_in("1002")
    with pytest.raises(RefusedAddressError):
        await change(bench, without)
