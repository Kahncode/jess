"""A row in every table of mail and of who you were in touch with, written as Jess writes them."""

import uuid
from datetime import datetime
from uuid import UUID

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.mail.finding import keep
from jess.commands.mail.setup import save_mailbox
from jess.commands.mail_follow_ups.following import follow_thread
from jess.commands.people.history import note_mail
from jess.db.mail_models import MailDraftRow, MailLabelRow
from jess.db.user import require_user
from jess.providers.mail import EmailRef, Headers, Person


async def fill_mail(session: AsyncSession, connection_id: UUID, now: datetime) -> None:
    """A mailbox with its labels, an email that was found and a draft Jess wrote."""
    await save_mailbox(session, connection_id, {"next_read_at": now})
    ref = EmailRef("18f1", "18f1")
    headers = Headers(
        ref, now, Person("marta@example.com", "Marta"), (), (), "Kick-off", sent=False, follows=False, automatic=False
    )
    await keep(session, connection_id, [headers])
    await note_mail(session, "1001", [headers])
    ids = {"user_id": await require_user(session), "connection_id": connection_id, "external_id": "1"}
    await session.execute(insert(MailLabelRow).values(label="task", **ids))
    await follow_thread(session, connection_id, "1", label="follow", labelled_at=now)
    await session.execute(insert(MailDraftRow).values(id=uuid.uuid7(), thread_id="1", version="1", **ids))
