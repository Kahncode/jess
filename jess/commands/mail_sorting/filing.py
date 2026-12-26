"""
Archiving and labelling what was sorted (D141, D148): effects on the trust ladder, never without the account's choice.

Where you allowed one, it is done as the emails are sorted. Otherwise it is asked once a day, for all of the day's
together: a card for each email would fill the Inbox (D144).
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.mail.organizing import acts_alone, organize
from jess.commands.mail_sorting.daily import last_evening
from jess.commands.runs.leases import HeldRun
from jess.db.connection_models import Connection
from jess.db.mail_models import EmailRow
from jess.db.mail_sorting_models import MailCorrection, SortedEmail
from shared.sign_in_contract import Permission

# In one go: emails, and labels, each of which is a card
_EMAILS, _LABELS = 100, 3


async def _to_file(
    session: AsyncSession, connection_id: UUID, now: datetime
) -> tuple[list[UUID], dict[str, list[UUID]]]:
    """What may be archived, and labelled, now: what you said matters stays in the inbox."""
    allowed = exists().where(
        Connection.id == connection_id,
        Connection.mail_organize,
        Connection.granted.contains([Permission.MAIL_ORGANIZE.value]),
    )
    of_account = select(SortedEmail.organized_at).join(EmailRow, EmailRow.id == SortedEmail.email_id)
    of_account = of_account.where(EmailRow.connection_id == connection_id)
    asked = of_account.where(SortedEmail.organized_at >= await last_evening(session, now)).limit(1)
    may_ask = (await session.execute(asked)).first() is None
    matters = exists().where(MailCorrection.email_id == SortedEmail.email_id, MailCorrection.matters)
    waiting = of_account.with_only_columns(SortedEmail.email_id, SortedEmail.archive & ~matters, SortedEmail.label)
    waiting = waiting.where(
        allowed, SortedEmail.organized_at.is_(None), SortedEmail.archive | SortedEmail.label.is_not(None)
    )
    rows = (await session.execute(waiting.order_by(EmailRow.at.desc()).limit(_EMAILS))).all()
    archive, labels = [], {}
    if may_ask or (rows and await acts_alone(session, connection_id, "mail.archive")):
        archive = [email_id for email_id, leaves, _ in rows if leaves]
    if may_ask or (rows and await acts_alone(session, connection_id, "mail.label")):
        for email_id, _, label in rows:
            if label is not None and (label in labels or len(labels) < _LABELS):
                labels.setdefault(label, []).append(email_id)
    return archive, labels


async def is_filing_due(session: AsyncSession, connection_id: UUID, now: datetime) -> bool:
    return any(await _to_file(session, connection_id, now))


async def file_away(held: HeldRun, connection_id: UUID, now: datetime) -> None:
    """Noted before it is asked: cut short, an email stays where it is rather than being asked about twice."""
    async with held.record.transaction() as session:
        archive, labels = await _to_file(session, connection_id, now)
        both = {*archive, *(each for some in labels.values() for each in some)}
        await session.execute(update(SortedEmail).where(SortedEmail.email_id.in_(both)).values(organized_at=now))
    if both:
        await organize(held, connection_id, archive=archive, label=labels)
