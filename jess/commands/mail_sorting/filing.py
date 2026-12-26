"""
Archiving and labelling what was sorted (D141, D148): effects on the trust ladder, never without the account's choice.

Where you allowed one, it is done as the emails are sorted. Otherwise it is asked once a day, for all of the day's
together: a card for each email would fill the Inbox (D144).
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import exists, false, or_, select, update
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
    of_account = select(SortedEmail.email_id).join(EmailRow, EmailRow.id == SortedEmail.email_id)
    of_account = of_account.where(EmailRow.connection_id == connection_id, allowed)
    latest = of_account.order_by(EmailRow.at.desc()).limit(_EMAILS)
    matters = exists().where(MailCorrection.email_id == SortedEmail.email_id, MailCorrection.matters)
    leaves = latest.where(SortedEmail.archive, SortedEmail.archive_asked_at.is_(None), ~matters)
    archive = list((await session.execute(leaves)).scalars())
    named = latest.add_columns(SortedEmail.label)
    named = named.where(SortedEmail.label.is_not(None), SortedEmail.label_asked_at.is_(None))
    labels: dict[str, list[UUID]] = {}
    for email_id, label in (await session.execute(named)).all():
        if label in labels or len(labels) < _LABELS:
            labels.setdefault(label, []).append(email_id)
    if not archive and not labels:
        return [], {}
    archives = await acts_alone(session, connection_id, "mail.archive")
    puts = await acts_alone(session, connection_id, "mail.label")
    # What your rule lets go alone asked you nothing
    marks = [(SortedEmail.archive_asked_at, archives), (SortedEmail.label_asked_at, puts)]
    evening = await last_evening(session, now)
    asked = of_account.where(or_(false(), *(mark >= evening for mark, alone in marks if not alone))).limit(1)
    may_ask = (await session.execute(asked)).first() is None
    return archive if may_ask or archives else [], labels if may_ask or puts else {}


async def is_filing_due(session: AsyncSession, connection_id: UUID, now: datetime) -> bool:
    return any(await _to_file(session, connection_id, now))


async def file_away(held: HeldRun, connection_id: UUID, now: datetime) -> None:
    """Noted before it is asked: cut short, an email stays where it is rather than being asked about twice."""
    async with held.record.transaction() as session:
        archive, labels = await _to_file(session, connection_id, now)
        labelled = [each for some in labels.values() for each in some]
        for ids, mark in ((archive, "archive_asked_at"), (labelled, "label_asked_at")):
            await session.execute(update(SortedEmail).where(SortedEmail.email_id.in_(ids)).values({mark: now}))
    if archive or labels:
        await organize(held, connection_id, archive=archive, label=labels)
