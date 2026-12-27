"""What an email is asked to be, and whom it goes to: found by code, from the email it answers and what you said."""

import mimetypes
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from uuid import UUID

from jess.commands.effects.actions import Answering, Recipient
from jess.commands.layer import CommandError
from jess.db.mail_models import EmailRow, MailDraftRow
from jess.providers.mail import DraftFile, Email, Headers, Person

_FILES = "files"
# What an email carries, encoded, through the broker
MOST_BYTES = 5 * 1024 * 1024


class CantWriteError(CommandError):
    code = "cant_write"


@dataclass(frozen=True)
class Wish:
    """One email. None: nothing was said, so a draft there is stays so, and a reply goes to who wrote."""

    connection_id: UUID
    # What to say, in the words of who asked. None: nobody said, the email itself calls for an answer
    say: str | None = None
    email: EmailRow | None = None
    draft: MailDraftRow | None = None
    to: tuple[str, ...] | None = None
    cc: tuple[str, ...] | None = None
    bcc: tuple[str, ...] | None = None
    subject: str | None = None
    reply_all: bool = False
    # Another language than the email's, by its code
    language: str | None = None
    files: tuple[DraftFile, ...] | None = None
    # It asks again after an email nobody answered: you always see it first
    chase: bool = False


@dataclass(frozen=True)
class Whom:
    to: tuple[str, ...]
    cc: tuple[str, ...] = ()
    bcc: tuple[str, ...] = ()

    @property
    def everyone(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys((*self.to, *self.cc, *self.bcc)))


def answers(email: Headers) -> tuple[Person, ...]:
    """Whom an answer goes to: where the email asks for it, else who wrote it. After your own, those you wrote to."""
    if email.sent:
        return email.to
    who = email.reply_to or email.sender
    return (who,) if who else ()


def answering(email: Headers) -> Answering | None:
    if email.sent or email.sender is None:
        return None
    sender = email.sender.address.lower()
    return Answering(sender=sender, reply_to=email.reply_to.address.lower() if email.reply_to else sender)


def whom(wish: Wish, answered: Email | None, now: Whom | None, own: Collection[str], *, everyone: bool) -> Whom:
    """`now`: whom the draft goes to already, perhaps by your edit. `everyone`: a reply to all."""
    found = now or Whom(())
    if answered is not None and (now is None or everyone):
        headers = answered.headers
        to = tuple(each.address.lower() for each in answers(headers))
        others = [each.address.lower() for each in (*headers.to, *headers.cc)] if everyone else []
        cc = tuple(dict.fromkeys(each for each in others if each not in own and each not in to))
        found = replace(found, to=to, cc=cc)
    said = {name: getattr(wish, name) for name in ("to", "cc", "bcc") if getattr(wish, name) is not None}
    found = replace(found, **said)
    if not found.everyone:
        words = "Say who it goes to"
        raise CantWriteError(words)
    return found


def named(emails: Sequence[Email], known: dict[str, str]) -> tuple[Recipient, ...]:
    """The names their emails give, under those you gave. A name only ever makes Jess ask."""
    people = {}
    for each in emails:
        headers = each.headers
        for one in (headers.sender, headers.reply_to, *headers.to, *headers.cc):
            if one is not None and (name := " ".join(one.name.split())[:200]):
                people[one.address.lower()] = name
    return tuple(Recipient(address=address, name=name) for address, name in sorted((people | known).items()))


def held_files(data: Path | None, names: Sequence[str]) -> tuple[DraftFile, ...]:
    """Those of the folder of files Jess keeps in `data`, by their path in it. Never one elsewhere, nor behind a link."""
    if data is None:
        words = "There is no data folder to take files from"
        raise CantWriteError(words)
    root = (data / _FILES).resolve()
    found = tuple(_held_file(root, each) for each in dict.fromkeys(names))
    if sum(len(each.content) for each in found) > MOST_BYTES:
        words = "The files are too large for an email: 5 MB at most, all together"
        raise CantWriteError(words)
    return found


def _held_file(root: Path, name: str) -> DraftFile:
    missing = "I have no such file"
    try:
        path = (root / name).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise CantWriteError(missing)
        if path.stat().st_size > MOST_BYTES:
            words = "This file is too large for an email: 5 MB at most"
            raise CantWriteError(words)
        content = path.read_bytes()
    except (OSError, ValueError) as error:
        raise CantWriteError(missing) from error
    kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return DraftFile(name=path.name, kind=kind, content=content)
