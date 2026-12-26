"""
"It matters" and "It doesn't matter" (D144): kept with who wrote the email and its subject, and given to the next sorting.

Those of the emails' own senders come first, then the closest: the same domain, then words that both subjects have.
"""

import uuid
from collections.abc import Sequence
from typing import Self
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Command, CommandError, Done, NotFoundError
from jess.commands.wording import plain_words
from jess.db.mail_models import EmailRow
from jess.db.mail_sorting_models import MailCorrection, SortedEmail
from jess.db.user import require_user

# Looked at, the latest first; then given for each sender, given as the closest, and past which no closest is added
_LATEST, _OF_A_SENDER, _CLOSEST, _MOST = 1_000, 5, 5, 40
# A word that says something of a subject
_LONG = 4


class SortedEmailNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such email among those I sorted")


class NotSortedError(CommandError):
    code = "not_sorted"

    def __init__(self) -> None:
        super().__init__("I haven't read this email")


class CorrectSorting(Command[None]):
    """Your word on whether an email matters. The same as how it was sorted takes back an earlier one."""

    command = "mail.correct"
    only_yours = True
    email_id: UUID
    matters: bool

    async def apply(self, session: AsyncSession) -> Done[None]:
        query = select(EmailRow, SortedEmail).join(SortedEmail, SortedEmail.email_id == EmailRow.id)
        found = (await session.execute(query.where(EmailRow.id == self.email_id))).one_or_none()
        if found is None:
            raise SortedEmailNotFoundError
        email, was = found
        if was.needs_you is None:
            raise NotSortedError
        if was.needs_you == self.matters:
            await session.execute(delete(MailCorrection).where(MailCorrection.email_id == email.id))
        else:
            kept = {name: getattr(email, name) for name in ("connection_id", "sender", "sender_name", "subject")}
            row = {"id": uuid.uuid7(), "user_id": await require_user(session), "email_id": email.id, **kept}
            new = insert(MailCorrection).values(**row, matters=self.matters)
            await session.execute(
                new.on_conflict_do_update(index_elements=["email_id"], set_={"matters": self.matters})
            )
        return Done(f"Noted: this email {_said(matters=self.matters)}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.mail_sorting.examples import example_sorted  # noqa: PLC0415 - examples use the commands

        return cls(email_id=await example_sorted(session), matters=False)


def _said(*, matters: bool) -> str:
    return "matters" if matters else "doesn't matter"


async def corrections_for(session: AsyncSession, emails: Sequence[EmailRow]) -> list[MailCorrection]:
    """What the sorting of these is given: their senders' first, all of them, then the closest while there is room."""
    query = select(MailCorrection).order_by(MailCorrection.id.desc()).limit(_LATEST)
    known = list((await session.execute(query)).scalars())
    senders = dict.fromkeys(each.sender.casefold() for each in emails if each.sender)
    given = [each for one in senders for each in [every for every in known if _is(every, one)][:_OF_A_SENDER]]
    close = [each for email in emails for each in _closest(email, known)]
    return list(dict.fromkeys([*given, *close]))[: max(_MOST, len(given))]


def _is(correction: MailCorrection, sender: str) -> bool:
    return correction.sender is not None and correction.sender.casefold() == sender


def _closest(email: EmailRow, known: Sequence[MailCorrection]) -> list[MailCorrection]:
    said, domain = _words(email.subject), _domain(email.sender)
    scored = [
        ((domain is not None and _domain(each.sender) == domain, len(said & _words(each.subject))), each)
        for each in known
    ]
    near = [(score, each) for score, each in scored if any(score)]
    return [each for _, each in sorted(near, key=lambda pair: pair[0], reverse=True)[:_CLOSEST]]


def _words(subject: str) -> set[str]:
    return {each for each in plain_words(subject) if len(each) >= _LONG}


def _domain(address: str | None) -> str | None:
    return address.rpartition("@")[2].casefold() if address else None


def told_of(correction: MailCorrection) -> tuple[str, str]:
    """The words of someone else, to mark, and what you said of them."""
    name, address = correction.sender_name, correction.sender or "nobody"
    return f"From {name} ({address}): {correction.subject}", _said(matters=correction.matters)
