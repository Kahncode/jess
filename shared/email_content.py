"""
An email as it would leave, read back from its bytes: whom it goes to, and what it says and carries.

`jess` shows this on the card, and `secrets` reads the same from what it is asked to send, with this same code. An email
that could be read two ways is refused, never guessed at: also one whose HTML form doesn't say what its plain one does.
"""

import hashlib
import re
from collections.abc import Iterator
from dataclasses import dataclass
from email import message_from_bytes
from email.message import EmailMessage
from email.policy import SMTP
from html.parser import HTMLParser

from shared.mail_contract import MailSend, SentFile

_BREAKS = frozenset({"br", "p", "div", "li", "tr", "h1", "h2", "h3", "blockquote"})
_UNSEEN = frozenset({"style", "script", "title"})
_LINK_START = re.compile(r"(?:mailto:|https?://)", re.IGNORECASE)
# What Gmail's plain form writes for bold, italics and quotes, and where it breaks lines
_MARKS = re.compile(r"[\s*_>]+")


class UnreadableEmailError(ValueError):
    """It names people in a way that can be read otherwise, or asks for answers elsewhere."""


@dataclass(frozen=True)
class EmailFile:
    name: str
    kind: str
    content: bytes


@dataclass(frozen=True)
class EmailContent:
    # Addresses alone, in lower case
    to: tuple[str, ...]
    cc: tuple[str, ...]
    bcc: tuple[str, ...]
    subject: str
    text: str
    files: tuple[EmailFile, ...]
    # The digest of its HTML form, when it has one
    html: str | None = None
    in_reply_to: str = ""
    references: str = ""

    def sending(self, draft: str) -> MailSend:
        """What an approval holds of it. `draft`: the provider's id of the draft it is."""
        files = tuple(SentFile(name=each.name, digest=digest_of(each.content)) for each in self.files)
        text = digest_of(self.text.encode())
        whom = {"to": self.to, "cc": self.cc, "bcc": self.bcc}
        return MailSend(draft=draft, **whom, subject=self.subject, text=text, html=self.html, files=files)


def digest_of(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def parsed(raw: bytes) -> EmailMessage:
    message = message_from_bytes(raw, policy=SMTP)
    assert isinstance(message, EmailMessage)  # noqa: S101 - as this policy makes it
    return message


def read_email(raw: bytes) -> EmailContent:
    """Raises `UnreadableEmailError`."""
    message = parsed(raw)
    if message.defects or any(name.lower() == "reply-to" or name.lower().startswith("resent-") for name in message):
        raise UnreadableEmailError
    try:
        text, html, files = _parts(message)
        return EmailContent(
            to=_addresses(message, "To"),
            cc=_addresses(message, "Cc"),
            bcc=_addresses(message, "Bcc"),
            subject=_line(message, "Subject"),
            text=text,
            files=files,
            html=html,
            in_reply_to=_line(message, "In-Reply-To"),
            references=_line(message, "References"),
        )
    except UnreadableEmailError:
        raise
    except (ValueError, LookupError, AttributeError, IndexError, RecursionError) as error:
        # The library's own, on a header or a part made to break it
        raise UnreadableEmailError from error


def _line(message: EmailMessage, name: str) -> str:
    found = message.get_all(name, [])
    if len(found) > 1:
        raise UnreadableEmailError
    return " ".join(str(found[0]).split()) if found else ""


def _addresses(message: EmailMessage, name: str) -> tuple[str, ...]:
    found = message.get_all(name, [])
    if len(found) > 1 or any(each.defects for each in found):
        raise UnreadableEmailError
    addresses = [each.addr_spec.lower() for header in found for each in header.addresses]
    if not all(each.isascii() and each.count("@") == 1 and not set(each) & set(' "<>,;:') for each in addresses):
        raise UnreadableEmailError
    return tuple(addresses)


def _leaves(message: EmailMessage) -> Iterator[EmailMessage]:
    if message.is_multipart() and message.get_content_maintype() == "multipart":
        for each in message.iter_parts():
            assert isinstance(each, EmailMessage)  # noqa: S101 - as this policy makes it
            yield from _leaves(each)
    else:
        yield message


def _parts(message: EmailMessage) -> tuple[str, str | None, tuple[EmailFile, ...]]:
    """Its text, from the plain form when it has one, and the digest of the HTML one. Whatever else it carries is a file."""
    texts: dict[str, str] = {}
    files: list[EmailFile] = []
    for part in _leaves(message):
        kind, name = part.get_content_type(), part.get_filename()
        is_text = (
            kind in {"text/plain", "text/html"} and name is None and part.get_content_disposition() != "attachment"
        )
        if is_text and kind not in texts:
            texts[kind] = str(part.get_content())
        else:
            content = part.get_payload(decode=True)
            # An email passed on whole has parts of its own
            content = content if isinstance(content, bytes) else part.as_bytes()
            files.append(EmailFile(" ".join((name or "").split())[:255], kind, content))
    text, html = texts.get("text/plain", ""), texts.get("text/html")
    if html is not None:
        shown = _Shown(html)
        text = text if text.strip() else shown.text
        if not _says_the_same(text, shown):
            raise UnreadableEmailError
    text = "\n".join(each.rstrip() for each in text.splitlines()).strip()
    return text, None if html is None else digest_of(html.encode()), tuple(files)


class _Shown(HTMLParser):
    """What an HTML form says, and where its links lead."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self._said: list[str] = []
        self._unseen = 0
        # Of each list it is in, the number of its last line, None in one with bullets
        self._lists: list[int | None] = []
        self.links: set[str] = set()
        # It shows an image that isn't in the email
        self.has_outside_image = False
        self.feed(html)
        # What it still holds back, as after a lone `&`
        self.close()

    @property
    def text(self) -> str:
        return "".join(self._said)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._unseen += tag in _UNSEEN
        if tag in _BREAKS:
            self._said.append("\n")
        given = {name: value or "" for name, value in attrs}
        if tag in {"ol", "ul"}:
            self._lists.append(0 if tag == "ol" else None)
        elif tag == "li" and self._lists:
            last = self._lists[-1]
            self._lists[-1] = None if last is None else last + 1
            self._said.append("- " if last is None else f"{last + 1}. ")
        elif tag in {"a", "area"} and "href" in given:
            self.links.add(given["href"].strip())
        elif tag == "img":
            self.has_outside_image |= not given.get("src", "").lower().startswith("cid:")
            if given.get("alt"):
                self._said.append(f"[image: {given['alt']}]")

    def handle_endtag(self, tag: str) -> None:
        self._unseen = max(self._unseen - (tag in _UNSEEN), 0)
        if tag in {"ol", "ul"} and self._lists:
            self._lists.pop()

    def handle_data(self, data: str) -> None:
        if not self._unseen:
            self._said.append(" ".join(data.split()) if data.strip() else " ")


def _says_the_same(text: str, shown: _Shown) -> bool:
    """The same words, and every link written out: what isn't in the text would be on no card."""
    if shown.has_outside_image:
        return False
    plain, html = text, shown.text
    for link in shown.links:
        # Gmail writes `the plan <https://example.com/plan>`, and an address that is its own link once
        place = rf"(?:mailto:|https?://)?{re.escape(_LINK_START.sub('', link, count=1).rstrip('/'))}/?"
        if not re.search(rf"(?:^|[\s<(*_]){place}(?=[\])*_.,;:!?'\"]*(?:[\s>]|$))", text):
            return False
        plain, html = (re.sub(f"<{place}>", "", each) for each in (plain, html))
    return _MARKS.sub("", plain) == _MARKS.sub("", html)
