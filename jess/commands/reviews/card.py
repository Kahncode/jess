"""
A review's card (features §9b, D125): in the Inbox from its time until it is done or skipped.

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
from jess.commands.reviews.kinds import ReviewKind, name_of, words_of
from jess.commands.secrets.client import SecretsClient
from jess.db.models import Decision
from jess.db.review_models import Review

_START, _SKIP = "start", "skip"


class _ReviewCard(DecisionKind):
    template = Template.CHOOSE
    words = CardWords.OURS
    stays = True
    this_week = True
    undated = "It stays until the review is done or skipped"

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        from jess.commands.reviews.ending import SkipReview  # noqa: PLC0415 - which closes this card

        if isinstance(answer, ChooseAnswer) and answer.option == _SKIP:
            return SkipReview(review_id=UUID(card.matter_key.partition(":")[2]), from_card=True)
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


class WeeklyReviewCard(_ReviewCard):
    name = f"reviews.{ReviewKind.WEEKLY}"


class GoalsReviewCard(_ReviewCard):
    name = f"reviews.{ReviewKind.GOALS}"


register_kind(WeeklyReviewCard())
register_kind(GoalsReviewCard())


def _matter(kind: ReviewKind, review_id: UUID) -> str:
    return f"{kind}_review:{review_id}"


async def raise_review_card(session: AsyncSession, kind: ReviewKind, review_id: UUID) -> None:
    words = words_of(kind)
    options = [Option(key=_START, label="Start the review", suggested=True), Option(key=_SKIP, label=words.skip)]
    payload = ChoosePayload(title=f"Your {name_of(kind)} is ready", line=words.line, options=options)
    card = RaiseDecision(kind=f"reviews.{kind}", matter_key=_matter(kind, review_id), payload=payload)
    await card.apply(session)


async def close_card(session: AsyncSession, review: Review) -> None:
    query = select(Decision).where(
        Decision.matter_key == _matter(ReviewKind(review.kind), review.id), Decision.state == DecisionState.OPEN
    )
    for row in (await session.execute(query.with_for_update())).scalars().all():
        await close(session, row, DecisionState.DISMISSED, None)
