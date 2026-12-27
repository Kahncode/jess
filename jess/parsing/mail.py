"""Saved emails: who, when and what about, the text, and each attachment read as a file of its own."""

import re
from collections.abc import Callable, Iterator
from email import message_from_bytes, policy
from email.message import EmailMessage, Message
from typing import cast

from jess.parsing.budget import Budget, within
from jess.parsing.model import ParseError, Picture, Problem
from jess.parsing.words import of_html

# `jess.parsing.kinds.read_into`, which reads emails with this
type ReadInto = Callable[[Budget, bytes, str, int], tuple[str, bool]]

_HEADER = re.compile(rb"([!-9;-~]+):|[ \t]")
_TELLING = {b"to", b"cc", b"date", b"subject", b"message-id", b"received", b"mime-version", b"return-path"}
_SHOWN = ("From", "To", "Cc", "Date", "Subject")
_HEADERS_WITHIN = 64 * 1024
# An email in an email in an email
_DEPTH = 3
# A logo or a mark that counts who opened it, shown in the text
_SMALL = 8 * 1024


def is_email(content: bytes) -> bool:
    """It starts with a sender and two more of an email's headers, and nothing else."""
    found: set[bytes] = set()
    for line in _start(content)[:_HEADERS_WITHIN].splitlines():
        if not line.strip():
            break
        if (header := _HEADER.match(line)) is None:
            return False
        if header[1]:
            found.add(header[1].lower())
    return b"from" in found and len(found & _TELLING) > 1


def _start(content: bytes) -> bytes:
    # The line a mailbox's file puts before each
    return content.split(b"\n", 1)[-1] if content.startswith(b"From ") else content


def read(budget: Budget, content: bytes, name: str, depth: int, read_into: ReadInto) -> None:
    message = cast("EmailMessage", message_from_bytes(_start(content), policy=policy.default))
    texts, attached = [_headers(message)], []
    for part in _leaves(message):
        if _is_text(part):
            texts.append(_text(part))
        else:
            attached.append(part)
    # Before what is in it
    at, notes = len(budget.parts), []
    for number, part in enumerate(attached, start=1):
        file = _name(part) or f"Attachment {number}"
        if (why := _attachment(budget, part, within(name, file), depth, read_into)) is not None:
            notes.append(f"[{file}: {why}]")
    inside = budget.parts[at:]
    del budget.parts[at:]
    budget.text(name, "\n\n".join(each for each in (*texts, "\n".join(notes)) if each.strip()))
    budget.parts += inside


def _headers(message: Message) -> str:
    lines = []
    for each in _SHOWN:
        try:
            value = message.get(each)
        except Exception:  # noqa: BLE001, S112 - the library fails in many ways on one that breaks the rules
            continue
        if value is not None:
            lines.append(f"{each}: {' '.join(str(value).split())}")
    return "\n".join(lines)


def _leaves(message: Message) -> Iterator[Message]:
    """Its parts that hold something: of the ways it says the same, the plain one."""
    if message.get_content_type() == "message/rfc822" or not message.is_multipart():
        yield message
        return
    parts = cast("list[Message]", message.get_payload())
    if message.get_content_type() == "multipart/alternative":
        plain = [each for each in parts if each.get_content_type() == "text/plain" and _text(each).strip()]
        others = [each for each in parts if not each.get_content_type().startswith("text/")]
        parts = [plain[0], *others] if plain else parts[-1:]
    for each in parts:
        yield from _leaves(each)


def _is_text(part: Message) -> bool:
    return part.get_content_type() in {"text/plain", "text/html"} and not _name(part) and not _is_attached(part)


def _is_attached(part: Message) -> bool:
    return part.get_content_disposition() == "attachment"


def _name(part: Message) -> str:
    return part.get_filename() or ""


def _text(part: Message) -> str:
    content = cast("bytes", part.get_payload(decode=True) or b"")
    try:
        text = content.decode(part.get_content_charset("utf-8"), "replace")
    except LookupError, ValueError:
        text = content.decode("utf-8", "replace")
    return of_html(text) if part.get_content_type() == "text/html" else text


def _attachment(budget: Budget, part: Message, name: str, depth: int, read_into: ReadInto) -> str | None:
    """Add what is in it. Why it can't be read, None when it was."""
    if part.get_content_type() == "message/rfc822":
        content = cast("list[Message]", part.get_payload())[0].as_bytes()
    else:
        content = cast("bytes", part.get_payload(decode=True) or b"")
    if (picture := _picture(content)) is not None:
        if _is_attached(part) or len(content) > _SMALL:
            budget.picture(name, picture)
        return None
    if depth == _DEPTH:
        return "too deep in other emails for me to read"
    at = len(budget.parts)
    try:
        _, readable = read_into(budget, content, name, depth + 1)
    except ParseError as error:
        if error.code not in {Problem.PROTECTED, Problem.DAMAGED}:
            raise
        why = "protected by a password" if error.code == Problem.PROTECTED else "damaged"
    except MemoryError:
        raise
    except Exception:  # noqa: BLE001 - as `jess.parsing.child` takes it
        why = "damaged"
    else:
        return None if readable else "a kind of file I can't read yet"
    del budget.parts[at:]
    return why


def _picture(content: bytes) -> Picture | None:
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return Picture(media_type="image/png", content=content)
    if content.startswith(b"\xff\xd8\xff"):
        return Picture(media_type="image/jpeg", content=content)
    if content.startswith((b"GIF87a", b"GIF89a")):
        return Picture(media_type="image/gif", content=content)
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return Picture(media_type="image/webp", content=content)
    if content[4:8] == b"ftyp" and content[8:12] in {b"heic", b"heix", b"mif1", b"msf1"}:
        return Picture(media_type="image/heic", content=content)
    return None
