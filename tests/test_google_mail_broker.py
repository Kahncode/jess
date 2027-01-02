"""
What the broker of `secrets` lets out to Gmail (tech §1.5, §5.1): no deletion, and no email nobody allowed.

And the send probe, which says whether a token could.
"""

import base64
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import uuid7

import httpx2
import pytest

from jess_secrets.crypto import new_key
from jess_secrets.errors import EffectNotAllowedError, RefusedAddressError
from jess_secrets.google.access import AccessTokens
from jess_secrets.google.mail_probe import probe as self_check
from jess_secrets.google.send_probe import probe_sending
from jess_secrets.vault import Vault
from shared.drive_contract import DriveChoice, DriveSees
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
    choice = MailChoice(on=True, send=True, organize=True, auto_reply=True)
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
        "messages?labelIds=Label_1&maxResults=500",
        "messages/18f1?format=metadata",
        "messages/18f1/attachments/ANGjdJ8",
        "threads/18f1?format=full",
        "labels",
        "settings/vacation",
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
        ("GET", "messages?labelIds=Label_1&labelIds=TRASH", None),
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
_ALWAYS |= {"calendar.events.owned", "contacts.readonly", "drive.file"}
_MAIL = {"gmail.readonly", "gmail.labels", "gmail.drafts"}


@pytest.mark.parametrize(
    ("choice", "mail"),
    [
        (MailChoice(), set()),
        (MailChoice(on=True), _MAIL),
        (MailChoice(on=True, send=True), _MAIL | {"gmail.send"}),
        (MailChoice(on=True, organize=True), _MAIL | {"gmail.messages.modify"}),
        (MailChoice(on=True, auto_reply=True), _MAIL | {"gmail.settings.basic"}),
        (MailChoice(on=True, send=True, organize=True), _MAIL | {"gmail.send", "gmail.messages.modify"}),
    ],
)
async def test_google_is_asked_for_exactly_what_is_on(bench: Bench, choice: MailChoice, mail: set[str]) -> None:
    bench.choice = choice

    _, address = await bench.start()

    scopes = [each.removeprefix("https://www.googleapis.com/auth/") for each in _scopes(address)]
    assert sorted(scopes) == sorted({"openid"} | _ALWAYS | mail)


@pytest.mark.parametrize(
    ("drive", "more"),
    [
        (DriveChoice(sees=DriveSees.MEET), {"drive.meet.readonly"}),
        (DriveChoice(sees=DriveSees.FOLDERS, folders=("ski",)), {"drive.readonly"}),
        (DriveChoice(sees=DriveSees.FOLDERS, folders=("ski",), write=True), {"drive"}),
        (DriveChoice(sees=DriveSees.ALL), {"drive.readonly"}),
        (DriveChoice(sees=DriveSees.ALL, write=True), {"drive"}),
    ],
)
async def test_google_is_asked_for_what_you_chose_in_drive_alone(
    bench: Bench, drive: DriveChoice, more: set[str]
) -> None:
    bench.choice, bench.drive = MailChoice(), drive

    _, address = await bench.start()

    scopes = [each.removeprefix("https://www.googleapis.com/auth/") for each in _scopes(address)]
    assert sorted(scopes) == sorted({"openid"} | _ALWAYS | more)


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


async def test_the_self_check_finds_every_rule_for_mail_in_place() -> None:
    assert set((await self_check()).values()) == {True}
