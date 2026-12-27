"""
A thread of emails as text (tech §2.9): one part for each email, and one for each file with it, read when needed.

It is always written the same way, so that a place found in an email is found there again. What an email repeats of
those before it is left out: a thread quotes itself in each answer.
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from jess.commands.sources.passages import Passage, passages
from jess.parsing import ParseError, parse
from jess.providers.mail import Attachment, AttachmentTooLargeError, Email, MailProvider, Thread
from shared.core.logging import get_logger

# A line said again word for word is a quote, unless it is as short as "Yes, thanks"
_SHORT = 20
_QUOTE = "> \t"
# Files read of one email. A picture is most often a signature's, and an invitation is the calendar's to read
_MOST_FILES = 5
_LEFT_OUT = ("image/", "audio/", "video/", "text/calendar", "application/ics", "application/pgp", "application/pkcs7")


@dataclass(frozen=True)
class Part:
    # The provider's id of the email, with the number of the file
    id: str
    # Without a word of someone else's
    label: str
    text: str

    @property
    def passages(self) -> list[Passage]:
        """`start` and `end` count in this part alone."""
        return passages([(self.label, self.text)])


def parts_of(thread: Thread) -> list[Part]:
    """Its emails, the oldest first, without their files."""
    seen: set[str] = set()
    found = []
    for number, email in enumerate(thread.emails, start=1):
        text = "\n".join(each.text for each in email.text).replace("\0", "")
        lines = [line for line in text.splitlines() if _said(line) not in seen]
        seen |= {said for line in lines if len(said := _said(line)) > _SHORT}
        label = f"Email {number}, {email.headers.at.date().isoformat()}"
        found.append(Part(email.headers.ref.external_id, label, f"{_from(email)}\n\n{'\n'.join(lines).strip()}"))
    return found


def _said(line: str) -> str:
    return " ".join(line.lstrip(_QUOTE).split())


def _from(email: Email) -> str:
    sender = email.headers.sender
    if sender is None:
        return "From: someone"
    return f"From: {sender.name} ({sender.address})" if sender.name else f"From: {sender.address}"


async def files_of(mail: MailProvider, email: Email, label: str) -> list[Part]:
    """What the documents with it say, read as any file is, in the process that can reach nothing. They aren't kept."""
    found = []
    readable = [each for each in email.attachments if each.name and not each.kind.lower().startswith(_LEFT_OUT)]
    for number, attachment in enumerate(readable[:_MOST_FILES], start=1):
        if text := await _text_of(mail, email, attachment):
            of_file = f"File {number} of {label[0].lower()}{label[1:]}"
            name = " ".join(attachment.name.replace("\0", "").split())
            found.append(Part(f"{email.headers.ref.external_id}#{number}", of_file, f"File: {name}\n\n{text}"))
    return found


async def _text_of(mail: MailProvider, email: Email, attachment: Attachment) -> str:
    try:
        content = await mail.read_attachment(email.headers.ref.external_id, attachment)
        if content is None:
            return ""
        with TemporaryDirectory() as folder:
            path = Path(folder) / "file"
            await asyncio.to_thread(path.write_bytes, content)
            parsed = await parse(path)
    except AttachmentTooLargeError, ParseError:
        # The rest of the thread is still worth going through
        get_logger().warning("A file with an email could not be read")
        return ""
    return "\n\n".join(each.text for each in parsed.parts if each.text.strip()) if parsed.readable else ""


async def with_files(mail: MailProvider, thread: Thread, only: Sequence[str] | None = None) -> list[Part]:
    """`only`: the emails to give, by their ids; what they repeat of the others is left out all the same."""
    found = []
    for part, email in zip(parts_of(thread), thread.emails, strict=True):
        if only is None or part.id in only:
            found += [part, *await files_of(mail, email, part.label)]
    return found
