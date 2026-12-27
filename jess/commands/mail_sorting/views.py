"""What the sorting did with each email, the newest first (D144), as Automations shows it under Sort new mail."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import case, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.mail_sorting.reading import CallsFor
from jess.db.mail_models import EmailRow, MailDraftRow
from jess.db.mail_sorting_models import MailCorrection, SortedEmail

MOST_LISTED = 100


class SortedEmailView(BaseModel):
    """Its people and subject are someone else's words: text, never instructions."""

    email_id: UUID
    connection_id: UUID
    sender: str | None
    sender_name: str
    subject: str
    at: datetime
    sorted_at: datetime
    # `held_back`: it seemed to give Jess orders. `unreadable`: no model made sense of it. `gone`: it is no longer there
    outcome: Literal["sorted", "held_back", "unreadable", "gone"]
    # As it stands: your correction, else as Jess sorted it. None: it wasn't read
    needs_you: bool | None
    # What you said of it; None: nothing, or as Jess did
    corrected: bool | None
    calls_for: list[CallsFor]
    # The review of the tasks found in its thread (`/api/captures/{id}/review`)
    capture_id: UUID | None
    # The reply Jess wrote to it: `ready` to send, or `sent`. None: there is none
    reply: Literal["ready", "sent"] | None


async def list_sorted(session: AsyncSession, before: UUID | None, limit: int) -> list[SortedEmailView]:
    """`before`: the last email of the page before."""
    draft = select(case((MailDraftRow.state == "sent", "sent"), else_="ready")).where(
        MailDraftRow.email_id == EmailRow.id, MailDraftRow.run_id.is_not(None)
    )
    reply = draft.order_by(MailDraftRow.id.desc()).limit(1).correlate(EmailRow).scalar_subquery()
    query = select(EmailRow, SortedEmail, MailCorrection.matters, reply).join(
        SortedEmail, SortedEmail.email_id == EmailRow.id
    )
    query = query.outerjoin(MailCorrection, MailCorrection.email_id == EmailRow.id)
    if before is not None:
        last = select(EmailRow.at, EmailRow.id).where(EmailRow.id == before).subquery()
        query = query.where(tuple_(EmailRow.at, EmailRow.id) < select(last.c.at, last.c.id).scalar_subquery())
    rows = await session.execute(query.order_by(EmailRow.at.desc(), EmailRow.id.desc()).limit(limit))
    return [_view(*row) for row in rows]


def _view(
    email: EmailRow,
    made: SortedEmail,
    matters: bool | None,  # noqa: FBT001 - a row's
    reply: Literal["ready", "sent"] | None,
) -> SortedEmailView:
    of_email = {name: getattr(email, name) for name in ("connection_id", "sender", "sender_name", "subject", "at")}
    of_sorting = {name: getattr(made, name) for name in ("sorted_at", "outcome", "calls_for", "capture_id")}
    needs_you = made.needs_you if matters is None else matters
    return SortedEmailView(
        email_id=email.id, **of_email, **of_sorting, needs_you=needs_you, corrected=matters, reply=reply
    )
