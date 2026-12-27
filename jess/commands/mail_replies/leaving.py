"""
What becomes of a draft you said no to, or keep to send yourself (features §14): done once Undo is no longer offered.

Jess's draft is taken out of the mailbox. One you edited is yours: it stays, and Jess lets go of it.
"""

from datetime import timedelta
from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.templates import ANSWER, ConfirmAnswer
from jess.commands.decisions.views import DecisionState, database_now, get_decision
from jess.commands.mail.drafts import delete_draft
from jess.commands.mail_replies.kept import draft_row
from jess.commands.runs.parking import UNDO_FOR
from jess.commands.secrets.client import SecretsClient
from jess.db.mail_models import MailDraftRow
from jess.jobs import Work, defer_at, long_job
from jess.providers.mail import DraftChangedError
from jess.providers.problems import ProviderError
from jess.settings import get_settings

_TRY_AGAIN = timedelta(hours=1)


async def discard_later(session: AsyncSession, draft_id: UUID, decision_id: UUID) -> None:
    at = await database_now(session) + UNDO_FOR
    await defer_at(session, at, settle_draft, draft_id=str(draft_id), decision_id=str(decision_id))


@long_job(name="mail.settle_draft")
async def settle_draft(work: Work, draft_id: str, decision_id: str) -> None:
    client = SecretsClient(get_settings().secrets)
    try:
        await leave(work, client, UUID(draft_id), UUID(decision_id))
    finally:
        await client.close()


async def leave(work: Work, client: SecretsClient, draft_id: UUID, decision_id: UUID) -> None:
    try:
        await _leave(work, client, draft_id, decision_id)
    except ProviderError:
        async with work.transaction() as session:
            at = await database_now(session) + _TRY_AGAIN
            await defer_at(session, at, settle_draft, draft_id=str(draft_id), decision_id=str(decision_id))


async def _leave(work: Work, client: SecretsClient, draft_id: UUID, decision_id: UUID) -> None:
    async with work.transaction() as session:
        card, row = await get_decision(session, decision_id), await draft_row(session, draft_id, lock=True)
        # Undone since, or sent
        if card.state == DecisionState.OPEN or row is None or row.state != "open":
            return
        answer = ANSWER.validate_python(card.answer) if card.answer else None
        if isinstance(answer, ConfirmAnswer) and answer.confirmed:
            await let_go(session, draft_id)
            return
        try:
            await delete_draft(session, client, draft_id)
        except DraftChangedError:
            await let_go(session, draft_id)


async def let_go(session: AsyncSession, draft_id: UUID) -> None:
    """It is yours now, whatever becomes of it."""
    await session.execute(delete(MailDraftRow).where(MailDraftRow.id == draft_id))
