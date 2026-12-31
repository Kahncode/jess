"""
The review's card (features §9b, D125): in the Inbox from its time until it is done or skipped for that week.

Starting it leaves the card there, and so does Later: only the review's end closes it.
"""

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import close
from jess.commands.decisions.kinds import AnyAnswer, CardWords, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option, Template
from jess.commands.decisions.views import Answered, DecisionState, DecisionView
from jess.commands.layer import Command, Executed
from jess.commands.secrets.client import SecretsClient
from jess.db.models import Decision

KIND, _MATTER = "reviews.weekly", "weekly_review:"
_START, _SKIP = "start", "skip"
_LINE = "Last week, the loose ends, then the objectives and the plan of next week. You can stop and go on later."


class WeeklyReviewCard(DecisionKind):
    name = KIND
    template = Template.CHOOSE
    words = CardWords.OURS
    stays = True
    this_week = True
    undated = "It stays until the review is done or skipped"

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        from jess.commands.reviews.ending import SkipReview  # noqa: PLC0415 - which closes this card

        if isinstance(answer, ChooseAnswer) and answer.option == _SKIP:
            return SkipReview(review_id=review_of_card(card.matter_key), from_card=True)
        return None

    async def carry_out(
        self,
        session: AsyncSession,  # noqa: ARG002
        client: SecretsClient,  # noqa: ARG002
        card: DecisionView,
        answer: AnyAnswer,
    ) -> Executed[Answered] | None:
        if isinstance(answer, ChooseAnswer) and answer.option == _START:
            # It opens the review: nothing is decided, so the card stays
            return Executed(None, Answered(card=card, summary=card.payload.title))
        return None


register_kind(WeeklyReviewCard())


def review_of_card(matter_key: str) -> UUID:
    return UUID(matter_key.removeprefix(_MATTER))


async def raise_review_card(session: AsyncSession, review_id: UUID) -> None:
    options = [Option(key=_START, label="Start the review", suggested=True), Option(key=_SKIP, label="Skip this week")]
    payload = ChoosePayload(title="Your weekly review is ready", line=_LINE, options=options)
    await RaiseDecision(kind=KIND, matter_key=f"{_MATTER}{review_id}", payload=payload).apply(session)


async def close_card(session: AsyncSession, review_id: UUID) -> None:
    query = select(Decision).where(Decision.matter_key == f"{_MATTER}{review_id}", Decision.state == DecisionState.OPEN)
    for row in (await session.execute(query.with_for_update())).scalars().all():
        await close(session, row, DecisionState.DISMISSED, None)
