"""One Gmail message: its headers, its text and the names of its attachments."""

import base64
import binascii
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from email.errors import HeaderParseError
from email.header import decode_header, make_header
from email.utils import getaddresses

from pydantic import BaseModel, Field

from jess.providers.google.events import plain
from jess.providers.google.mail_text import split_html, split_quoted
from jess.providers.mail import (
    ADDRESS_LENGTH,
    PERSON_LENGTH,
    SUBJECT_LENGTH,
    TEXT_LENGTH,
    Attachment,
    Email,
    EmailRef,
    Headers,
    Passage,
    Person,
)
from shared.mail_contract import MailLabel

SENT, DRAFT = "SENT", "DRAFT"
_NAME_LENGTH = 255
_FORWARDED = ("fw:", "fwd:", "tr:", "wg:", "rv:", "i:")


class _Header(BaseModel):
    name: str
    value: str = ""


class _Body(BaseModel):
    attachment_id: str = Field(default="", alias="attachmentId")
    size: int = 0
    data: str = Field(default="", repr=False)


class Part(BaseModel):
    kind: str = Field(default="", alias="mimeType")
    filename: str = ""
    headers: list[_Header] = []
    body: _Body = _Body()
    parts: list[Part] = []

    def header(self, name: str) -> str:
        """The first of this name, decoded, on one line."""
        found = next((each.value for each in self.headers if each.name.lower() == name), "")
        return " ".join(plain(_decoded(found), len(found)).split())


class Message(BaseModel):
    id: str = Field(min_length=1)
    thread_id: str = Field(alias="threadId", min_length=1)
    label_ids: frozenset[str] = Field(default=frozenset(), alias="labelIds")
    # Milliseconds, as text
    internal_date: int = Field(default=0, alias="internalDate")
    payload: Part = Part()


def headers_of(message: Message, labels: Mapping[MailLabel, str]) -> Headers:
    part = message.payload
    subject, answered = part.header("subject")[:SUBJECT_LENGTH], part.header("references") or part.header("in-reply-to")
    return Headers(
        ref=EmailRef(message.id, message.thread_id),
        at=datetime.fromtimestamp(message.internal_date / 1000, UTC),
        sender=next(iter(people(part, "from")), None),
        to=people(part, "to"),
        cc=people(part, "cc"),
        subject=subject,
        sent=SENT in message.label_ids,
        follows=bool(answered) or subject.lower().startswith(_FORWARDED),
        automatic=_is_automatic(part),
        message_id=part.header("message-id"),
        references=answered,
        labels=labels_of(message.label_ids, labels),
        reply_to=next(iter(people(part, "reply-to")), None),
    )


def _is_automatic(part: Part) -> bool:
    """A list's, a machine's, or the answer of someone who is away: not every mailbox marks that one in the same way."""
    away = part.header("x-autoreply") or part.header("x-autorespond")
    replies = part.header("precedence").lower() in {"auto_reply", "auto-reply"}
    submitted = part.header("auto-submitted").lower() not in {"", "no"}
    return bool(part.header("list-unsubscribe") or away) or replies or submitted


def labels_of(ids: frozenset[str], labels: Mapping[MailLabel, str]) -> frozenset[MailLabel]:
    return frozenset(label for label, label_id in labels.items() if label_id in ids)


def email_of(message: Message, labels: Mapping[MailLabel, str]) -> Email:
    headers = headers_of(message, labels)
    own, quoted = _split(message.payload)
    own, quoted = own.strip()[:TEXT_LENGTH], quoted.strip()
    said = (Passage(own, headers.sent), Passage(quoted[: TEXT_LENGTH - len(own)], yours=False))
    return Email(
        headers=headers,
        text=tuple(each for each in said if each.text),
        attachments=tuple(_attachments(message.payload)),
    )


def people(part: Part, name: str) -> tuple[Person, ...]:
    """
    Everyone a header names. Decoded after it is taken apart: a name may hold a comma, or another's address.

    Whoever sends an email writes its headers: one nested too deep to be read names nobody, and never stops the rest.
    """
    values = [each.value for each in part.headers if each.name.lower() == name]
    try:
        named = getaddresses([plain(value, len(value)) for value in values])
    except RecursionError:
        return ()
    found = (
        Person(address.strip().casefold(), " ".join(plain(_decoded(who), PERSON_LENGTH).split()))
        for who, address in named
    )
    return tuple(each for each in found if "@" in each.address and len(each.address) <= ADDRESS_LENGTH)


def _decoded(text: str) -> str:
    try:
        return str(make_header(decode_header(text)))
    except HeaderParseError, LookupError, UnicodeError, ValueError:
        return text


def _split(part: Part) -> tuple[str, str]:
    """Its text before anything quoted, then the rest. Once a part quotes, all that follows it counts as quoted."""
    if _is_attachment(part):
        return "", ""
    if part.kind == "text/plain":
        return split_quoted(_text(part))
    if part.kind == "text/html":
        return split_html(_text(part))
    split = [_split(each) for each in part.parts]
    if part.kind == "multipart/alternative":
        # The same text in several forms: the plain one if it says something
        ordered = sorted(zip(part.parts, split, strict=True), key=lambda each: each[0].kind != "text/plain")
        return next((found for _, found in ordered if any(text.strip() for text in found)), ("", ""))
    own, quoted = "", ""
    for before, after in split:
        if quoted:
            quoted += f"\n{before}{after}"
        else:
            own, quoted = f"{own}\n{before}" if own else before, after
    return own, quoted


def _is_attachment(part: Part) -> bool:
    # An email passed on whole is one: what is in it isn't this email's text
    return bool(part.filename) or part.kind == "message/rfc822"


def _attachments(part: Part) -> Iterator[Attachment]:
    if _is_attachment(part):
        if part.body.attachment_id:
            name = " ".join(plain(_decoded(part.filename), _NAME_LENGTH).split())
            yield Attachment(part.body.attachment_id, name, part.kind, part.body.size)
        return
    for each in part.parts:
        yield from _attachments(each)


def _text(part: Part) -> str:
    content = decoded_bytes(part.body.data)
    declared = next((each.value for each in part.headers if each.name.lower() == "content-type"), "")
    charset = declared.lower().partition("charset=")[2].split(";")[0].strip(" \"'")
    for each in ("utf-8", charset):
        try:
            text = content.decode(each)
            break
        except UnicodeDecodeError, LookupError:
            continue
    else:
        text = content.decode("latin-1")
    return plain(text.replace("\r\n", "\n"), len(text))


def decoded_bytes(data: str) -> bytes:
    """Google leaves the padding out, or not."""
    try:
        return base64.urlsafe_b64decode(data.rstrip("=") + "=" * (-len(data.rstrip("=")) % 4))
    except binascii.Error, ValueError:
        return b""
