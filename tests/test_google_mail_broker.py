"""
What the broker of `secrets` lets out to Gmail (tech §1.5, §5.1): no deletion, and an email only as you allowed it.

And the send probe, which says whether a token could.
"""

import base64
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.policy import SMTP
from pathlib import Path
from typing import Any
from uuid import uuid7

import httpx2
import pytest

from jess_secrets.crypto import new_key
from jess_secrets.errors import EffectNotAllowedError, RefusedAddressError
from jess_secrets.google.access import AccessTokens
from jess_secrets.google.send_probe import probe_sending
from jess_secrets.vault import Vault
from shared.effect_contract import Claim, Grant, Level, TrustRule, TrustRules
from shared.email_content import read_email
from shared.mail_contract import CanSend
from shared.sign_in_contract import MailChoice, Permission, SignedInAccount
from tests.google_bench import USER, Bench

ME = "https://gmail.googleapis.com/gmail/v1/users/me"
RAW = base64.urlsafe_b64encode(b"To: marta@example.com\r\nSubject: Monday\r\n\r\nMonday works.\r\n").decode()


def body(content: object) -> bytes:
    return base64.b64encode(json.dumps(content).encode())


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    # Everything on, so that nothing below is refused by Google for lack of a permission
    choice = MailChoice(on=True, send=True, organize=True)
    return Bench(Vault.open(tmp_path / "vault.db", new_key()), choice=choice)


@pytest.fixture
async def account(bench: Bench) -> SignedInAccount:
    account = await bench.signed_in("1001")
    bench.google.requests.clear()
    return account


@pytest.mark.parametrize(
    "path",
    [
        "profile",
        "history?startHistoryId=1000&maxResults=500",
        "messages?q=in%3Asent&maxResults=10",
        "messages/18f1?format=metadata",
        "messages/18f1/attachments/ANGjdJ8",
        "threads/18f1?format=full",
        "labels",
        "drafts/r-1",
    ],
)
async def test_the_listed_reads_go_out(bench: Bench, account: SignedInAccount, path: str) -> None:
    await bench.send(account, url=f"{ME}/{path}")

    (sent,) = bench.google.requests
    assert (sent.method, str(sent.url)) == ("GET", f"{ME}/{path}")


@pytest.mark.parametrize("path", ["messages/send", "drafts/send", "messages%2Fsend", "drafts/%73end"])
async def test_sending_is_refused_with_a_token_that_could(bench: Bench, account: SignedInAccount, path: str) -> None:
    assert Permission.MAIL_SEND in account.granted

    for content in ({"raw": RAW}, {"id": "r-1"}):
        with pytest.raises(EffectNotAllowedError):
            await bench.send(account, method="POST", url=f"{ME}/{path}", body=body(content))

    assert bench.google.requests == []


async def test_a_claim_nothing_allows_or_of_another_action_sends_nothing(
    bench: Bench, account: SignedInAccount
) -> None:
    said = {"space": uuid7(), "target": "thread", "version": None, "digest": "0" * 64, "undoable": True}
    said |= {"reaches_others": False, "tainted": False, "answers_you": False, "grant": uuid7()}
    claim = said | {"action": "calendar.move"}

    with pytest.raises(EffectNotAllowedError):
        await bench.send(account, method="POST", url=f"{ME}/messages/send", body=body({"raw": RAW}), effect=claim)

    assert bench.google.requests == []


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
        body=body({"raw": base64.urlsafe_b64encode(raw).decode()}),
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


@pytest.mark.parametrize(
    ("method", "path", "content"),
    [
        # Deleting an email, in each way there is
        ("DELETE", "messages/18f1", None),
        ("POST", "messages/18f1/trash", None),
        ("POST", "messages/batchDelete", {"ids": ["18f1"]}),
        ("DELETE", "threads/18f1", None),
        ("POST", "threads/18f1/trash", None),
        ("POST", "messages/18f1/modify", {"addLabelIds": ["TRASH"]}),
        ("POST", "messages/batchModify", {"ids": ["18f1"], "addLabelIds": ["TRASH"]}),
        # Gmail's settings: a filter or an address to forward to would send mail out
        ("GET", "settings/filters", None),
        ("POST", "settings/filters", {"action": {"forward": "sam@example.org"}}),
        ("POST", "settings/forwardingAddresses", {"forwardingEmail": "sam@example.org"}),
        # A label that isn't Jess's, or another change to one
        ("POST", "labels", {"name": "Work"}),
        ("POST", "labels", {"name": "Jess", "labelListVisibility": "labelHide"}),
        ("DELETE", "labels/Label_1", None),
        # A draft of another form, or changed without the version it is of
        ("POST", "drafts", {"message": {"raw": RAW}, "id": "r-1"}),
        ("POST", "drafts?uploadType=media", {"message": {"raw": RAW}}),
        ("PUT", "drafts/r-1", {"message": {"raw": RAW}}),
        ("DELETE", "drafts/r-1", None),
        # Spam and the trash
        ("GET", "messages?includeSpamTrash=true", None),
        ("GET", "messages?labelIds=SPAM", None),
        # Another way in
        ("GET", "messages/18f1?alt=media", None),
        ("GET", "messages/..%2Fsettings", None),
        ("POST", "watch", {"topicName": "a"}),
    ],
)
async def test_what_isnt_listed_never_goes_out(
    bench: Bench, account: SignedInAccount, method: str, path: str, content: object
) -> None:
    given = {} if content is None else {"body": body(content)}

    with pytest.raises(RefusedAddressError):
        await bench.send(account, method=method, url=f"{ME}/{path}", **given)
    for host in (
        "https://gmail.googleapis.com/batch/gmail/v1",
        "https://gmail.googleapis.com/upload/gmail/v1/users/me",
    ):
        with pytest.raises(RefusedAddressError):
            await bench.send(account, method=method, url=f"{host}/{path}", **given)

    assert bench.google.requests == []


async def test_a_draft_is_changed_and_deleted_only_at_its_version(bench: Bench, account: SignedInAccount) -> None:
    box = bench.google.accounts["1001"].mail
    draft = box.put_draft(None, {"Subject": "Monday"}, "Monday works.")
    seen = box.drafts[draft]
    write = {"url": f"{ME}/drafts/{draft}", "headers": {"If-Match": seen}}
    # You change it in Gmail
    box.put_draft(draft, {"Subject": "Monday"}, "Tuesday, rather.")

    changed = await bench.send(account, method="PUT", body=body({"message": {"raw": RAW}}), **write)
    deleted = await bench.send(account, method="DELETE", **write)

    assert (changed, deleted) == (412, 412)
    assert {each.method for each in bench.google.requests} == {"GET"}
    write["headers"] = {"If-Match": box.drafts[draft]}
    assert await bench.send(account, method="PUT", body=body({"message": {"raw": RAW}}), **write) == 200
    # Google would not know what it is
    assert "if-match" not in bench.google.requests[-1].headers


async def probe(bench: Bench, account: SignedInAccount) -> CanSend:
    tokens = AccessTokens(bench.vault, bench.http, lambda: bench.now)
    found = (await probe_sending(bench.vault, tokens, user=USER, connection=account.connection)).can_send
    assert bench.google.accounts["1001"].mail.sent == []
    return found


@pytest.mark.parametrize(
    ("choice", "found"),
    [(MailChoice(on=True, organize=True), CanSend.NO), (MailChoice(on=True, send=True), CanSend.YES)],
)
async def test_the_probe_says_whether_the_token_could_send(bench: Bench, choice: MailChoice, found: CanSend) -> None:
    bench.choice = choice

    assert await probe(bench, await bench.signed_in("1001")) is found


type _Google = Callable[[httpx2.Request], httpx2.Response]


@pytest.mark.parametrize(
    ("status", "content", "found"),
    [
        # It looked at the content, so the permission was enough, whatever its list says
        (400, {}, CanSend.YES),
        (404, {}, CanSend.YES),
        (403, {"error": {"errors": [{"reason": "insufficientPermissions"}]}}, CanSend.NO),
        (403, {"error": {"errors": [{"reason": "domainPolicy"}]}}, CanSend.NOT_VERIFIED),
        (429, {}, CanSend.NOT_VERIFIED),
        (503, {}, CanSend.NOT_VERIFIED),
    ],
)
async def test_the_probe_reads_googles_answer(
    bench: Bench, status: int, content: dict[str, Any], found: CanSend
) -> None:
    bench.choice = MailChoice(on=True)
    account = await bench.signed_in("1001")
    google: _Google = bench.google

    def answers(request: httpx2.Request) -> httpx2.Response:
        sends = request.url.path.endswith("/send")
        return httpx2.Response(status, json=content) if sends else google(request)

    bench.http = httpx2.AsyncClient(transport=httpx2.MockTransport(answers))

    assert await probe(bench, account) is found


_ALWAYS = {"calendar.calendarlist.readonly", "calendar.events.readonly", "calendar.app.created"}
_ALWAYS |= {"calendar.events.owned", "contacts.readonly"}
_MAIL = {"gmail.readonly", "gmail.labels", "gmail.drafts"}


@pytest.mark.parametrize(
    ("choice", "mail"),
    [
        (MailChoice(), set()),
        (MailChoice(on=True), _MAIL),
        (MailChoice(on=True, send=True), _MAIL | {"gmail.send"}),
        (MailChoice(on=True, organize=True), _MAIL | {"gmail.messages.modify"}),
        (MailChoice(on=True, send=True, organize=True), _MAIL | {"gmail.send", "gmail.messages.modify"}),
    ],
)
async def test_google_is_asked_for_exactly_what_is_on(bench: Bench, choice: MailChoice, mail: set[str]) -> None:
    bench.choice = choice

    _, address = await bench.start()

    scopes = [each.removeprefix("https://www.googleapis.com/auth/") for each in _scopes(address)]
    assert sorted(scopes) == sorted({"openid"} | _ALWAYS | mail)


def _scopes(address: str) -> list[str]:
    return httpx2.URL(address).params["scope"].split()


async def test_the_token_goes_to_gmail_only_once_mail_was_allowed(bench: Bench) -> None:
    bench.choice = MailChoice()
    account = await bench.signed_in("1001")

    with pytest.raises(RefusedAddressError):
        await bench.send(account, url=f"{ME}/profile")


def test_nothing_is_on_beside_mail_turned_off() -> None:
    for more in ({"send": True}, {"organize": True}):
        with pytest.raises(ValueError, match="mail"):
            MailChoice.model_validate(more)
