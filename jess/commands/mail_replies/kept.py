"""The drafts Jess wrote, as rows: which one is open, and what became of it. No command writes them (`jess.db.mail_models`)."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.effects.emails import EmailTold
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.parking import carry_sources
from jess.db.mail_models import MailDraftRow
from jess.db.time_models import Run
from shared.email_content import EmailContent, digest_of
from shared.mail_contract import SentFile


def told(email: EmailContent) -> EmailTold:
    files = tuple(SentFile(name=each.name, digest=digest_of(each.content)) for each in email.files)
    said = {"subject": email.subject, "text": email.text, "html": email.html, "files": files}
    return EmailTold.model_validate({"to": email.to, "cc": email.cc, "bcc": email.bcc} | said)


async def draft_row(session: AsyncSession, draft_id: UUID, *, lock: bool = False) -> MailDraftRow | None:
    query = select(MailDraftRow).where(MailDraftRow.id == draft_id).execution_options(populate_existing=True)
    return (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()


async def open_in(session: AsyncSession, connection_id: UUID, thread_id: str) -> MailDraftRow | None:
    """The draft that answers this thread, if Jess wrote one already: there is never a second."""
    query = select(MailDraftRow).where(
        MailDraftRow.connection_id == connection_id,
        MailDraftRow.thread_id == thread_id,
        MailDraftRow.state == "open",
    )
    return (await session.execute(query.order_by(MailDraftRow.id.desc()).limit(1))).scalar_one_or_none()


async def left_open(session: AsyncSession, connection_id: UUID | None = None) -> Sequence[MailDraftRow]:
    """Those not sent yet, the newest first."""
    query = select(MailDraftRow).where(MailDraftRow.state != "sent", MailDraftRow.run_id.is_not(None))
    if connection_id is not None:
        query = query.where(MailDraftRow.connection_id == connection_id)
    return (await session.execute(query.order_by(MailDraftRow.id.desc()))).scalars().all()


async def note(session: AsyncSession, draft_id: UUID, **values: Any) -> None:  # noqa: ANN401 - its columns
    await session.execute(update(MailDraftRow).where(MailDraftRow.id == draft_id).values(**values))


async def carry_from(session: AsyncSession, before: UUID | None, held: HeldRun) -> None:
    """A run writes again what another wrote: what that one had read, and its taint, are its own too."""
    if before is None or before == held.id:
        return
    await carry_sources(session, before, held.id)
    if (await session.execute(select(Run.tainted).where(Run.id == before))).scalar_one_or_none():
        await session.execute(update(Run).where(Run.id == held.id).values(tainted=True))
