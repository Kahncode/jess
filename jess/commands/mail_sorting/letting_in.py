"""Reading one email anyway, though it seemed to give Jess orders: on its own, among those its card is about (D148)."""

from typing import Self
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import close
from jess.commands.decisions.views import DecisionState, get_decision
from jess.commands.injection import strangers
from jess.commands.injection.warning import AnswerWarning
from jess.commands.layer import Command, Done
from jess.commands.mail_sorting.learning import SortedEmailNotFoundError
from jess.db.injection_models import CheckedText
from jess.db.mail_sorting_models import SortedEmail


class ReadEmailAnyway(Command[None]):
    """The next sorting reads it, still marked as someone else's words."""

    command = "mail.read_anyway"
    only_yours = True
    email_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        query = select(CheckedText.decision_id, CheckedText.digest).join(
            SortedEmail, SortedEmail.digest == CheckedText.digest
        )
        found = (await session.execute(query.where(SortedEmail.email_id == self.email_id))).one_or_none()
        if found is None or found.decision_id is None:
            raise SortedEmailNotFoundError
        card = await get_decision(session, found.decision_id, lock=True)
        if card.kind == strangers.KIND:
            answer = strangers.AnswerStrangers(decision_id=card.id, read=True, digest=found.digest)
            return await answer.apply(session)
        if card.state == DecisionState.OPEN:
            await close(session, card, DecisionState.DISMISSED, None)
        return await AnswerWarning(decision_id=card.id, read=True).apply(session)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.mail_sorting.examples import example_held  # noqa: PLC0415 - as in `learning`

        return cls(email_id=await example_held(session))
