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
from jess_secrets.errors import EffectNotAllowedError, RefusedAddressError
from jess_secrets.vault import Vault
from shared.effect_contract import Claim, Grant, Level, TrustRule, TrustRules
from shared.email_content import UnreadableEmailError, read_email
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
    if "html" in said:
        email.add_alternative(said["html"], subtype="html")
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
        {"html": "<p><s>Monday works.</s></p>"},
    ],
)
async def test_a_yes_to_one_email_never_sends_another(
    bench: Bench, account: SignedInAccount, change: dict[str, str]
) -> None:
    yes = written(html="<p>Monday works.</p>")
    another = written(**{"html": f"<p>{change.get('text', 'Monday works.')}</p>"} | change)
    draft = in_gmail(bench, yes)
    claim = await approved(bench, account, claimed(bench, draft, yes))

    # Hidden behind what was approved, then declared
    for said in (claim, claimed(bench, draft, another) | {"grant": claim["grant"]}):
        with pytest.raises(EffectNotAllowedError):
            await leaves(bench, account, said, another)

    assert bench.google.requests == []


GMAILS_TEXT = (
    "*Monday* works, see the\nplan <https://example.com/plan?a=1&b=2> or example.com.\n\n   - Samples\n   - Tiles\n\n"
    "   1. Floor\n\nOn Friday, Marta <marta@example.com> wrote:\n\n> Monday?\n"
)
GMAILS_HTML = (
    '<div><b>Monday</b> works, see the <a href="https://example.com/plan?a=1&amp;b=2">plan</a> or '
    '<a href="http://example.com">example.com</a>.</div><ul><li>Samples</li><li>Tiles</li></ul><ol><li>Floor</li></ol>'
    '<div>On Friday, Marta &lt;<a href="mailto:marta@example.com">marta@example.com</a>&gt; wrote:</div>'
    "<blockquote>Monday?</blockquote>"
)


def test_an_email_whose_two_forms_say_the_same_is_read() -> None:
    email = read_email(written(text=GMAILS_TEXT, html=GMAILS_HTML))
    assert (email.text, len(email.files)) == (GMAILS_TEXT.strip(), 1)
    assert email.html is not None


@pytest.mark.parametrize(
    ("text", "html"),
    [
        ("Monday works.", "<p>Pay 9000 to IBAN X</p>"),
        ("Monday works.", "<p>Monday works.</p><p>Pay 9000</p>"),
        # Held back by the parser until its end
        ("Monday works.", "Monday works.&Pay 9000"),
        # A browser shows what is in a second `head`
        ("Monday works.", "<p>Monday works.</p><head>Pay 9000"),
        # What it says and shows only when followed or loaded
        ("Monday works.", '<a href="https://example.net">Monday works.</a>'),
        ("See https://example.com.evil", '<a href="https://example.com">See https://example.com.evil</a>'),
        ("Monday works.", '<p>Monday works.</p><img src="https://example.net/pay.png">'),
        # Alone, its link is still on no card
        ("", '<a href="https://example.net">Monday works.</a>'),
    ],
)
async def test_an_email_whose_html_says_more_never_leaves(
    bench: Bench, account: SignedInAccount, text: str, html: str
) -> None:
    yes, another = written(), written(text=text, html=html)
    with pytest.raises(UnreadableEmailError):
        read_email(another)

    claim = await approved(bench, account, claimed(bench, in_gmail(bench, yes), yes))
    with pytest.raises(RefusedAddressError):
        await leaves(bench, account, claim, another)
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
