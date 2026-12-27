"""An email leaves `secrets` only as you allowed it (tech §1.5, D142): this draft, to these people, saying this."""

import base64
import json
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.policy import SMTP
from pathlib import Path
from typing import Any
from uuid import uuid7

import pytest

from jess_secrets.crypto import new_key
from jess_secrets.errors import EffectNotAllowedError
from jess_secrets.vault import Vault
from shared.effect_contract import Claim, Grant, Level, TrustRule, TrustRules
from shared.email_content import read_email
from shared.sign_in_contract import MailChoice, SignedInAccount
from tests.google_bench import USER, Bench

ME = "https://gmail.googleapis.com/gmail/v1/users/me"


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(Vault.open(tmp_path / "vault.db", new_key()), choice=MailChoice(on=True, send=True))


@pytest.fixture
async def account(bench: Bench) -> SignedInAccount:
    account = await bench.signed_in("1001")
    bench.google.requests.clear()
    return account


SPACE = uuid7()


def written(**change: str) -> bytes:
    """An email to Marta, its lines as `change` says."""
    said = {"to": "marta@example.com", "subject": "Monday", "text": "Monday works.", "file": "The plan"} | change
    email = EmailMessage(policy=SMTP)
    email["To"], email["Subject"] = said["to"], said["subject"]
    for header in ("Cc", "Bcc"):
        if header in said:
            email[header] = said[header]
    email.set_content(said["text"])
    email.add_attachment(said["file"].encode(), maintype="application", subtype="pdf", filename="plan.pdf")
    return email.as_bytes()


def in_gmail(bench: Bench, raw: bytes) -> str:
    box = bench.google.accounts["1001"].mail
    return box.put_draft(None, {"Subject": "Monday"}, "Monday works.", raw=base64.urlsafe_b64encode(raw).decode())


def claimed(bench: Bench, draft: str, raw: bytes, **change: Any) -> dict[str, Any]:  # noqa: ANN401
    """The sending of this draft, as `jess` declares it."""
    send = read_email(raw).sending(draft)
    said = {"action": "mail.send", "space": SPACE, "target": draft, "digest": "0" * 64, "send": send}
    said |= {"version": bench.google.accounts["1001"].mail.drafts[draft], "recipients": sorted(send.everyone)}
    return said | {"reaches_others": True, "undoable": False, "tainted": True, "answers_you": False} | change


async def approved(bench: Bench, account: SignedInAccount, claim: dict[str, Any]) -> dict[str, Any]:
    """You said yes to it: the claim, with its grant."""
    said = Claim.model_validate(claim).model_dump(include={"action", "digest", "target", "version", "send"})
    until = datetime.now(UTC) + timedelta(minutes=5)
    grant = Grant(id=uuid7(), user=USER, connection=account.connection, expires_at=until, **said)
    await bench.broker.keep_grant(grant)
    return claim | {"grant": grant.id}


async def leaves(bench: Bench, account: SignedInAccount, claim: dict[str, Any], raw: bytes, path: str = "") -> int:
    return await bench.send(
        account,
        method="POST",
        url=f"{ME}/{path or 'messages/send'}",
        headers={"If-Match": claim["version"]},
        body=base64.b64encode(json.dumps({"raw": base64.urlsafe_b64encode(raw).decode()}).encode()),
        effect=claim,
    )


async def test_an_approved_email_leaves_once(bench: Bench, account: SignedInAccount) -> None:
    raw = written()
    claim = await approved(bench, account, claimed(bench, in_gmail(bench, raw), raw))

    assert await leaves(bench, account, claim, raw) == 200
    with pytest.raises(EffectNotAllowedError):
        await leaves(bench, account, claim, raw)

    assert bench.google.accounts["1001"].mail.sent_texts() == ["Monday works."]


@pytest.mark.parametrize(
    "change",
    [
        {"to": "sam@example.org"},
        {"to": "marta@example.com, sam@example.org"},
        {"Cc": "sam@example.org"},
        {"Bcc": "sam@example.org"},
        {"subject": "Tuesday"},
        {"text": "Tuesday works."},
        {"file": "Another plan"},
    ],
)
async def test_a_yes_to_one_email_never_sends_another(
    bench: Bench, account: SignedInAccount, change: dict[str, str]
) -> None:
    yes, another = written(), written(**change)
    draft = in_gmail(bench, yes)
    claim = await approved(bench, account, claimed(bench, draft, yes))

    # Hidden behind what was approved, then declared
    for said in (claim, claimed(bench, draft, another) | {"grant": claim["grant"]}):
        with pytest.raises(EffectNotAllowedError):
            await leaves(bench, account, said, another)

    assert bench.google.requests == []


async def test_a_yes_doesnt_send_a_draft_changed_since(bench: Bench, account: SignedInAccount) -> None:
    raw, box = written(), bench.google.accounts["1001"].mail
    draft = in_gmail(bench, raw)
    claim = await approved(bench, account, claimed(bench, draft, raw))
    box.put_draft(draft, {"Subject": "Monday"}, "Tuesday, rather.")

    assert await leaves(bench, account, claim, raw) == 412

    assert box.sent_texts() == []


async def test_a_draft_is_never_sent_by_its_id(bench: Bench, account: SignedInAccount) -> None:
    raw = written()
    claim = await approved(bench, account, claimed(bench, in_gmail(bench, raw), raw))

    # Google would send whatever it says by then
    with pytest.raises(EffectNotAllowedError):
        await leaves(bench, account, claim, raw, "drafts/send")

    assert bench.google.requests == []


@pytest.mark.parametrize(
    ("allowed", "leaves_it"),
    [([], False), ([None], False), (["marta@example.com"], False), (["marta@example.com", "sam@example.org"], True)],
)
async def test_without_a_yes_only_a_rule_naming_everyone_sends(
    bench: Bench, account: SignedInAccount, allowed: list[str | None], *, leaves_it: bool
) -> None:
    """Its run read an email: a rule for everyone isn't enough."""
    raw = written(Bcc="sam@example.org")
    about = {"connection": account.connection, "action": "mail.send", "space": SPACE, "level": Level.SILENT}
    rules = [TrustRule.model_validate(about | {"recipient": each}) for each in allowed]
    await bench.broker.keep_rules(TrustRules(user=USER, rules=rules))
    claim = claimed(bench, in_gmail(bench, raw), raw)

    if leaves_it:
        assert await leaves(bench, account, claim, raw) == 200
    else:
        with pytest.raises(EffectNotAllowedError):
            await leaves(bench, account, claim, raw)

    assert len(bench.google.accounts["1001"].mail.sent_texts()) == int(leaves_it)
