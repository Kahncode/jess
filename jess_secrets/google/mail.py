"""
The only requests the broker sends to Gmail (tech §5.1, D141, D142), checked here whatever `jess` says.

- reading: new mail, a search, a thread, an email, an attachment, the labels, a draft. Never with Spam and Trash;
- making one of Jess's labels, by its name;
- a new draft, and a change or the deletion of one, which names the version it is of (`If-Match`). Gmail has no such
  check: the draft is read just before, here, and refused as Google would when it is another version;
- emails archived, or given one label of yours, in one request, only as the very effect that your yes or a rule allows
  (`jess_secrets.effects`), for a sign-in with that permission; and the reverse, only as your undo;
- an email sent, only as the very effect that your yes or a rule allows, and only while its draft is as you saw it: its
  recipients, subject, text and files are read here from the bytes that leave, and are those that were allowed. Only
  `messages/send`, which says all of it: `drafts/send` names a draft alone, and Google lists no permission of ours for it;
- the automatic reply, read and changed (`jess_secrets.google.auto_reply`), for a sign-in with that permission.

No other request is listed, so an email is never deleted or moved to the trash, and none of Gmail's other settings is
ever read or changed.
"""

import re
from base64 import urlsafe_b64decode
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from http import HTTPStatus
from typing import Annotated, Literal
from urllib.parse import parse_qsl, unquote

import httpx2
from pydantic import AfterValidator, BaseModel, Field, StringConstraints, ValidationError

from jess_secrets.errors import EffectNotAllowedError, RefusedAddressError
from jess_secrets.google.allowlist import GMAIL_HOST, Address
from jess_secrets.google.auto_reply import SETTINGS, checked_reply
from shared.effect_contract import Claim
from shared.email_content import read_email
from shared.forward_contract import ForwardResponse
from shared.mail_contract import INBOX, LABEL_NAMES, OWN_LABEL, SEND_MAIL, MailAction, MailChange
from shared.secrets_contract import Data
from shared.sign_in_contract import Permission

_ME = ("gmail", "v1", "users", "me")
_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
# Google gives an attachment another, long id at each read
_ATTACHMENT_ID = re.compile(r"[A-Za-z0-9_-]{1,2048}")
_READ_HEADERS = frozenset({"accept"})
_WRITE_HEADERS = frozenset({"accept", "content-type", "if-match"})


def _address(*path: str | re.Pattern[str], parameters: frozenset[str] = frozenset()) -> Address:
    return Address(GMAIL_HOST, (*_ME, *path), parameters)


# `includeSpamTrash` is in none
_READS = (
    _address("profile", parameters=frozenset({"fields"})),
    _address("history", parameters=frozenset({"fields", "maxResults", "pageToken", "startHistoryId"})),
    _address("messages", parameters=frozenset({"fields", "labelIds", "maxResults", "pageToken", "q"})),
    _address("messages", _ID, parameters=frozenset({"fields", "format"})),
    _address("messages", _ID, "attachments", _ATTACHMENT_ID, parameters=frozenset({"fields"})),
    _address("threads", _ID, parameters=frozenset({"fields", "format"})),
    _address("labels", parameters=frozenset({"fields"})),
    _address("drafts", _ID, parameters=frozenset({"fields", "format"})),
)
_NEW_LABEL = _address("labels")
_NEW_DRAFT = _address("drafts")
_DRAFT = _address("drafts", _ID)
_ORGANIZE = _address("messages", "batchModify")
_SEND = _address("messages", "send")
_SENDS = (_SEND, _address("drafts", "send"))
_API = f"https://{GMAIL_HOST}/{'/'.join(_ME)}"


def _known(name: str) -> str:
    if name not in LABEL_NAMES.values():
        msg = "not one of Jess's labels"
        raise ValueError(msg)
    return name


class _NewLabel(Data):
    name: Annotated[str, AfterValidator(_known)]


class _DraftMessage(Data):
    # The whole email, as it would be sent
    raw: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]+={0,2}$")]
    thread_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,128}$")] | None = Field(
        default=None, alias="threadId"
    )


class _DraftBody(Data):
    message: _DraftMessage


class _Organized(Data):
    ids: tuple[str, ...]
    add: Annotated[tuple[str, ...], Field(alias="addLabelIds")] = ()
    remove: Annotated[tuple[str, ...], Field(alias="removeLabelIds")] = ()


class _KeptMessage(BaseModel):
    id: str


class _KeptDraft(BaseModel):
    message: _KeptMessage


@dataclass(frozen=True)
class MailRequest:
    """
    A request that may go out.

    `draft` and `version`: the draft it changes or sends, only while this is its version. `needs`: what the sign-in must allow.
    """

    method: Literal["GET", "POST", "PUT", "DELETE"]
    body: bytes = b""
    draft: str | None = None
    version: str | None = None
    needs: Permission | None = None

    @property
    def headers(self) -> dict[str, str]:
        return {"Content-Type": "application/json"} if self.body else {}


def is_mail(url: httpx2.URL) -> bool:
    return url.host == GMAIL_HOST


def mail_request(
    method: str, url: httpx2.URL, headers: Mapping[str, str], body: bytes, effect: Claim | None = None
) -> MailRequest:
    """`effect`: the one it is for, already found allowed. Raises `EffectNotAllowedError` for one that sends anything else, `RefusedAddressError` for any other that isn't listed."""
    given = {name.lower(): value for name, value in headers.items()}
    if any(send.host == url.host and url.path == f"/{'/'.join(map(str, send.path))}" for send in _SENDS):
        if method != "POST" or not _SEND.allows(url) or len(given) != len(headers):
            raise EffectNotAllowedError
        return _sent(given, body, effect)
    if len(given) != len(headers):
        raise RefusedAddressError
    if SETTINGS.allows(url):
        change = checked_reply(method, given, body, effect)
        return MailRequest("PUT" if change else "GET", change, needs=Permission.MAIL_AUTO_REPLY)
    if method == "GET":
        listed = any(read.allows(url) for read in _READS) and _by_own_label(url)
        if body or not given.keys() <= _READ_HEADERS or not listed:
            raise RefusedAddressError
        return MailRequest("GET")
    if method == "POST" and _ORGANIZE.allows(url) and given.keys() <= {"accept", "content-type"}:
        return MailRequest("POST", _organized(body, effect), needs=Permission.MAIL_ORGANIZE)
    return _write(method, url, given, body)


def _by_own_label(url: httpx2.URL) -> bool:
    """Emails are listed by a label of yours at most: never Spam or the trash, which a label of Gmail's names too."""
    asked = parse_qsl(url.raw_path.decode("ascii").partition("?")[2], keep_blank_values=True)
    return all(OWN_LABEL.fullmatch(value) for name, value in asked if name == "labelIds")


def _write(method: str, url: httpx2.URL, given: Mapping[str, str], body: bytes) -> MailRequest:
    if not given.keys() <= _WRITE_HEADERS:
        raise RefusedAddressError
    version = given.get("if-match")
    if method == "POST" and version is None:
        if _NEW_LABEL.allows(url):
            return MailRequest("POST", _checked(_NewLabel, body))
        if _NEW_DRAFT.allows(url):
            return MailRequest("POST", _checked(_DraftBody, body))
    if version is not None and _ID.fullmatch(version) and _DRAFT.allows(url):
        draft = unquote(url.path.rpartition("/")[2])
        if method == "PUT":
            return MailRequest("PUT", _checked(_DraftBody, body), draft, version)
        if method == "DELETE" and not body:
            return MailRequest("DELETE", b"", draft, version)
    raise RefusedAddressError


def _sent(given: Mapping[str, str], body: bytes, effect: Claim | None) -> MailRequest:
    """The request is the effect: this draft, to these people, with this subject, text and files, and no others."""
    if effect is None or effect.send is None or effect.action != SEND_MAIL:
        raise EffectNotAllowedError
    if not given.keys() <= _WRITE_HEADERS or effect.version is None or given.get("if-match") != effect.version:
        raise RefusedAddressError
    checked = _checked(_DraftMessage, body)
    try:
        email = read_email(urlsafe_b64decode(_DraftMessage.model_validate_json(checked).raw))
        said = email.sending(effect.send.draft)
    except ValueError:
        raise RefusedAddressError from None
    declared = frozenset(effect.recipients), effect.reaches_others, effect.undoable
    if said != effect.send or not said.everyone or declared != (said.everyone, True, False):
        raise EffectNotAllowedError
    return MailRequest("POST", checked, effect.send.draft, effect.version, Permission.MAIL_SEND)


def _organized(body: bytes, effect: Claim | None) -> bytes:
    """The request is the effect: its emails, or fewer, archived or labelled so. Raises `RefusedAddressError`."""
    checked = _checked(_Organized, body)
    asked = _Organized.model_validate_json(checked)
    change = None if effect is None else effect.mail
    if (
        effect is None
        or change is None
        or not asked.ids
        or not set(asked.ids) <= set(change.ids)
        or (asked.add, asked.remove) != (change.add, change.remove)
    ):
        raise RefusedAddressError
    if effect.target != change.target or effect.reaches_others or not _is_its_shape(effect, change):
        raise RefusedAddressError
    return checked


def _is_its_shape(effect: Claim, change: MailChange) -> bool:
    """What each action may do, so that allowing one never allows another."""
    archives = (change.add, change.remove) == ((), (INBOX,))
    labels = not change.remove and _is_own_label(change.add)
    if effect.action == MailAction.ARCHIVE:
        return archives
    if effect.action == MailAction.LABEL:
        return labels
    if effect.action != MailAction.PUT_BACK or effect.grant is None:
        return False
    return (change.add, change.remove) == ((INBOX,), ()) or (not change.add and _is_own_label(change.remove))


def _is_own_label(places: tuple[str, ...]) -> bool:
    return len(places) == 1 and OWN_LABEL.fullmatch(places[0]) is not None


def _checked(form: type[Data], body: bytes) -> bytes:
    """Written again from what was checked, so nothing is read one way here and another way at Google."""
    try:
        return form.model_validate_json(body).model_dump_json(exclude_none=True, by_alias=True).encode()
    except ValidationError:
        # Without its cause, which quotes the email
        raise RefusedAddressError from None


async def stops(request: MailRequest, ask: Callable[[str], Awaitable[ForwardResponse]]) -> ForwardResponse | None:
    """
    The answer that ends a change to a draft, or its sending, before it leaves, None when it may go.

    What you write between this read and the change would be lost: Gmail offers nothing to close that moment.
    """
    if request.draft is None:
        return None
    answer = await ask(f"{_API}/drafts/{request.draft}?format=minimal&fields=message(id)")
    if answer.status != HTTPStatus.OK:
        return answer
    try:
        kept = _KeptDraft.model_validate_json(answer.body)
    except ValidationError:
        raise RefusedAddressError from None
    if kept.message.id != request.version:
        return ForwardResponse.model_construct(status=HTTPStatus.PRECONDITION_FAILED, headers=[], body=b"")
    return None
