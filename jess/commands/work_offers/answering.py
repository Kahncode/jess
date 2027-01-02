"""Your answer to an offer (features §9): Do it, I'll do it myself, or Not this one, which are both final for that task."""

from typing import Any, Literal, Self, override
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.views import Outcome
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.task_work import OfferBeside
from jess.commands.decisions.templates import ChooseAnswer, Template
from jess.commands.decisions.views import DecisionView
from jess.commands.effects.actions import OWN
from jess.commands.effects.trust import SetTrustRule
from jess.commands.effects.work_actions import work_action
from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.series import clock
from jess.commands.work_offers.asking_less import offer_to_stop_asking
from jess.commands.work_offers.cards import DO, MINE, OFFER, matter_of, offer_beside, title_of
from jess.commands.work_offers.kinds import seen_by_you
from jess.commands.work_offers.offering import OfferWork, become_task, begin
from jess.commands.work_offers.standing import is_over, task_it_is
from jess.db.capture_models import CaptureThing
from jess.db.work_offer_models import WorkKind, WorkOffer
from jess.jobs import defer
from shared.effect_contract import Level


class NotOfferedError(CommandError):
    code = "not_offered"

    def __init__(self) -> None:
        super().__init__("This isn't offered any more")


class AnswerOffer(Command[None]):
    """
    Your word on an offer: only you say it, and only here, or in Settings, is a kind of work allowed.

    A yes starts the work, and whose task it is doesn't change. With `dont_ask_again`, the next of its kind in its space
    starts by itself.
    """

    command = "work.answer"
    only_yours = True
    offer_id: UUID
    answer: Literal["do", "mine", "leave"]
    dont_ask_again: bool = False

    async def apply(self, session: AsyncSession) -> Done[None]:
        query = select(WorkOffer).where(WorkOffer.id == self.offer_id, WorkOffer.state == "open", ~is_over())
        offer = await session.scalar(query.with_for_update().execution_options(populate_existing=True))
        kind = None if offer is None else await session.get(WorkKind, offer.kind_id)
        if offer is None or kind is None:
            raise NotOfferedError
        name = await title_of(session, offer)
        state = "accepted" if self.answer == DO else "refused"
        await session.execute(
            update(WorkOffer).where(WorkOffer.id == offer.id).values(state=state, answered_at=clock.now())
        )
        await session.refresh(offer)
        if self.answer != DO:
            await self._leave(session, offer)
            words = f'"{name}" is yours' if self.answer == MINE else f'Left "{name}" alone'
            return Done(f"{words}. I won't offer it again", None, space_id=kind.space_id)
        await seen_by_you(session, kind.id)
        said = f"On it: what I make for {await begin(session, offer)} will be on the task"
        if self.dont_ask_again:
            action = work_action(kind.id)
            await SetTrustRule(connection=OWN, action=action, space_id=kind.space_id, level=Level.TELL).apply(session)
            said += f". Next time I {kind.name}, and tell you after"
        else:
            await defer(session, offer_to_stop_asking, kind_id=str(kind.id))
        return Done(said, None, space_id=kind.space_id)

    async def _leave(self, session: AsyncSession, offer: WorkOffer) -> None:
        """Of something found in a source: yours to do makes it a task of yours, and leaving it, nothing."""
        if offer.item_id is not None:
            return
        if self.answer == MINE:
            item_id = await become_task(session, offer)
        else:
            # The task it is about, if any, keeps your no
            item_id = await task_it_is(session, offer.thing_id)
            skipped = update(CaptureThing).where(CaptureThing.id == offer.thing_id)
            await session.execute(skipped.values(outcome=Outcome.SKIPPED))
        await session.execute(update(WorkOffer).where(WorkOffer.id == offer.id).values(item_id=item_id))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        wanted = await OfferWork.example(session)
        await execute(session, wanted, actor=Actor.YOU)
        query = select(WorkOffer.id).where(WorkOffer.item_id == wanted.item_id)
        return cls(offer_id=(await session.scalars(query)).one(), answer="do", dont_ask_again=True)


class WorkOffered(DecisionKind):
    """It can be left for later, and never notifies: it has no time to decide by."""

    name = OFFER
    template = Template.CHOOSE
    stays = True
    undated = "An offer: the task goes on without it"

    @override
    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        if not isinstance(answer, ChooseAnswer):
            return None
        given = {"answer": answer.option, "dont_ask_again": bool(answer.dont_ask_again)}
        return AnswerOffer.model_validate({"offer_id": card.matter_key.removeprefix(matter_of("")), **given})

    @override
    async def beside(self, session: AsyncSession, card: DecisionView) -> OfferBeside | None:
        offer = await session.get(WorkOffer, UUID(card.matter_key.removeprefix(matter_of(""))))
        return None if offer is None else await offer_beside(session, offer)


register_kind(WorkOffered())
