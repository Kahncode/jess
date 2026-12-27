"""
New mail (tech §5.1): each email found once, and of each its ids, people, subject and date kept, never its text.

A read starts from where the last complete one ended, so what arrived while Jess was down is found by the next. When the
provider no longer knows that place, every email since is listed by date. The place moves only once all of it is kept:
a read cut short, or one with a lot to read, is taken up by the next, which leaves out what is kept already.

Every request is made before anything is written, as for the calendars (`jess.commands.calendars.syncing`).
"""

import asyncio
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import Text, any_, literal, select
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.mail_models import EmailRow, Mailbox
from jess.db.user import require_user
from jess.providers.mail import EmailRef, Headers, MailProvider, NewMail, PositionForgottenError
from jess.providers.problems import ProviderError
from shared.mail_contract import MailLabel

# What a mailbox just connected starts with
FIRST = timedelta(days=14)
# Listed again before the last complete read: the provider's dates and the read's needn't agree
_MARGIN = timedelta(days=1)
# Emails kept by one read, so each is short and none is lost with the next
AT_ONCE = 200
_TOGETHER = 8


@dataclass(frozen=True)
class Found:
    headers: tuple[Headers, ...]
    # Where the next read starts, None when there is more to read from the same place
    position: str | None
    # The threads given the label "Jess", once all of it is read
    labelled: frozenset[str] = frozenset()
    # What stopped it. What was read before is good
    error: ProviderError | None = None


async def find_new(session: AsyncSession, mail: MailProvider, connection_id: UUID, now: datetime) -> Found:
    """What isn't kept yet. Raises a `ProviderError` when nothing could be read."""
    query = select(Mailbox.position, Mailbox.complete_at).where(Mailbox.connection_id == connection_id)
    box = (await session.execute(query)).one_or_none()
    position, complete_at = box or (None, None)
    listed = await _list(mail, position, complete_at - _MARGIN if complete_at else now - FIRST)
    known = await _known(session, connection_id, [each.external_id for each in listed.found])
    new = [each for each in listed.found if each.external_id not in known]
    headers: list[Headers] = []
    for start in range(0, len(new), _TOGETHER):
        if len(headers) >= AT_ONCE:
            return Found(tuple(headers), None)
        together = new[start : start + _TOGETHER]
        read = await asyncio.gather(*(mail.read_headers(each.external_id) for each in together), return_exceptions=True)
        headers += [each for each in read if isinstance(each, Headers)]
        for each in read:
            if isinstance(each, ProviderError):
                return Found(tuple(headers), None, error=each)
            if isinstance(each, BaseException):
                raise each
    return Found(tuple(headers), listed.position, listed.labelled)


async def _list(mail: MailProvider, position: str | None, since: datetime) -> NewMail:
    if position is not None:
        try:
            return await mail.read_new(position)
        except PositionForgottenError:
            pass
    # Before the list: what arrives meanwhile is found again, from there
    now = await mail.position()
    return NewMail(await mail.list_since(since), now)


async def _known(session: AsyncSession, connection_id: UUID, ids: Sequence[str]) -> set[str]:
    query = select(EmailRow.external_id).where(
        EmailRow.connection_id == connection_id, EmailRow.external_id == any_(literal(list(ids), ARRAY(Text)))
    )
    return set((await session.execute(query)).scalars())


async def read_labelled(mail: MailProvider) -> dict[MailLabel, tuple[EmailRef, ...]]:
    """The emails you handed to Jess with a label that follows their thread. Raises a `ProviderError`."""
    return {label: await mail.labelled(label) for label in (MailLabel.FOLLOW, MailLabel.MANAGE)}


async def missing(
    session: AsyncSession,
    mail: MailProvider,
    connection_id: UUID,
    labelled: Mapping[MailLabel, Sequence[EmailRef]] | None,
    found: Sequence[Headers],
) -> tuple[Headers, ...]:
    """Of those labelled, the ones Jess never read, such as one older than the first read. The newest first."""
    refs = {each.external_id: each for refs in (labelled or {}).values() for each in refs}
    known = await _known(session, connection_id, list(refs)) | {each.ref.external_id for each in found}
    new = [each for each in refs if each not in known][:AT_ONCE]
    read: list[Headers | None] = []
    for start in range(0, len(new), _TOGETHER):
        read += await asyncio.gather(*(mail.read_headers(each) for each in new[start : start + _TOGETHER]))
    return tuple(each for each in read if each is not None)


async def keep(session: AsyncSession, connection_id: UUID, found: Sequence[Headers]) -> None:
    user_id = await require_user(session)
    rows = [
        {"id": uuid.uuid7(), "user_id": user_id, "connection_id": connection_id} | _values(each.ref, each)
        for each in found
    ]
    if rows:
        await session.execute(insert(EmailRow).values(rows).on_conflict_do_nothing())


def _values(ref: EmailRef, headers: Headers) -> dict[str, object]:
    return {
        "external_id": ref.external_id,
        "thread_id": ref.thread_id,
        "at": headers.at,
        "sender": headers.sender.address if headers.sender else None,
        "sender_name": headers.sender.name if headers.sender else "",
        "to_addresses": [each.address for each in headers.to],
        "cc_addresses": [each.address for each in headers.cc],
        "subject": headers.subject,
        "sent": headers.sent,
        "automatic": headers.automatic,
        "untrusted": not headers.your_subject,
    }
