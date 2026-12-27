"""
An email as it would leave, read back from its bytes: whom it goes to, and what it says and carries.

`jess` shows this on the card, and `secrets` reads the same from what it is asked to send, with this same code. An email
that could be read two ways is refused, never guessed at.
"""

import hashlib
from collections.abc import Iterator
from dataclasses import dataclass
from email import message_from_bytes
from email.message import EmailMessage
from email.policy import SMTP
from html.parser import HTMLParser

from shared.mail_contract import MailSend, SentFile

_BREAKS = frozenset({"br", "p", "div", "li", "tr", "h1", "h2", "h3", "blockquote"})
_UNSEEN = frozenset({"style", "script", "head", "title"})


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
    in_reply_to: str = ""
    references: str = ""

    def sending(self, draft: str) -> MailSend:
        """What an approval holds of it. `draft`: the provider's id of the draft it is."""
        files = tuple(SentFile(name=each.name, digest=digest_of(each.content)) for each in self.files)
        text = digest_of(self.text.encode())
        return MailSend(draft=draft, to=self.to, cc=self.cc, bcc=self.bcc, subject=self.subject, text=text, files=files)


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
        text, files = _parts(message)
        return EmailContent(
            to=_addresses(message, "To"),
            cc=_addresses(message, "Cc"),
            bcc=_addresses(message, "Bcc"),
            subject=_line(message, "Subject"),
            text=text,
            files=files,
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


def _parts(message: EmailMessage) -> tuple[str, tuple[EmailFile, ...]]:
    """Its text, from the plain form when it has one. Whatever else it carries, but the other form, is a file."""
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
    text = texts.get("text/plain", "")
    if not text.strip() and "text/html" in texts:
        text = _shown(texts["text/html"])
    return "\n".join(each.rstrip() for each in text.splitlines()).strip(), tuple(files)


class _Shown(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.said: list[str] = []
        self._unseen = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:  # noqa: ARG002
        self._unseen += tag in _UNSEEN
        if tag in _BREAKS:
            self.said.append("\n")

    def handle_endtag(self, tag: str) -> None:
        self._unseen = max(self._unseen - (tag in _UNSEEN), 0)

    def handle_data(self, data: str) -> None:
        if not self._unseen:
            self.said.append(" ".join(data.split()) if data.strip() else " ")


def _shown(html: str) -> str:
    parser = _Shown()
    parser.feed(html)
    return "".join(parser.said)
