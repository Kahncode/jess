"""
Answering a card, or dismissing it (features §9b, D47): one tap applies at once, with Undo.

The card is locked while the answer runs, and the answer names the version it answers: a card that changed, expired or
was closed since refuses it, with the reason and the card as it is now. So the same answer sent twice applies once,
and of two answers sent together, one applies and the other gets the card as the first left it. The answer and what it
runs are one change set: undoing it undoes both and reopens the card, while nothing it wrote changed since (D53).
"""

from typing import Annotated, Self
from uuid import UUID

from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import ActionRef, close, leave_for_later, run_answer
from jess.commands.decisions.kinds import KINDS, ApprovalKind, get_kind
from jess.commands.decisions.templates import Answer, ApproveAnswer, answer_error
from jess.commands.decisions.views import (
    Answered,
    DecisionState,
    DecisionView,
    InvalidAnswerError,
    StaleDecisionError,
    StaleReason,
    StandingDecisionError,
    card_view,
    database_now,
    get_decision,
    item_space,
)
from jess.commands.layer import Actor, Command, Done, Executed, execute
from jess.commands.secrets.client import SecretsClient
from jess.db.models import Decision

Version = Annotated[int, Field(ge=1)]


async def open_card(session: AsyncSession, decision_id: UUID, version: int) -> tuple[Decision, DecisionView]:
    """The card, locked until the transaction ends, if it is still open at this version; refused otherwise."""
    row = await get_decision(session, decision_id, lock=True)
    card = card_view(row, await database_now(session))
    if card.state is not DecisionState.OPEN:
        raise StaleDecisionError(card.state.value, card)
    if row.version != version:
        reason: StaleReason = "changed"
        raise StaleDecisionError(reason, card)
    if (kind := KINDS.get(row.kind)) is not None and kind.standing:
        raise StandingDecisionError
    return row, card


class AnswerDecision(Command[Answered]):
    command = "decisions.answer"
    decision_id: UUID
    version: Version
    answer: Answer

    async def prepare(self, session: AsyncSession) -> None:
        """What the command it runs needs recorded before it, such as what you changed in the brain by hand."""
        row = await get_decision(session, self.decision_id)
        if row.state != DecisionState.OPEN:
            return
        if row.action and isinstance(self.answer, ApproveAnswer) and self.answer.approved:
            await ActionRef.model_validate(row.action).build().prepare(session)
        card = card_view(row, await database_now(session))
        kind = KINDS.get(row.kind)
        if kind is None or answer_error(card.payload, self.answer):
            return  # refused by `apply`
        if (command := kind.command(card, self.answer)) is not None:
            await command.prepare(session)

    async def apply(self, session: AsyncSession) -> Done[Answered]:
        row, card = await open_card(session, self.decision_id, self.version)
        if error := answer_error(card.payload, self.answer):
            raise InvalidAnswerError(error)
        done = await run_answer(session, row, self.answer, await database_now(session))
        await close(session, row, DecisionState.ANSWERED, self.answer)
        kind = get_kind(row.kind)
        said = await kind.said(session, card, self.answer)
        summary = said or (done.summary if done is not None else f"Answered: {card.payload.title}")
        space_id = done.space_id if done is not None else await item_space(session, row.item_id)
        now = await database_now(session)
        held = await kind.held(session, card, self.answer)
        answered = Answered(card=card_view(row, now), summary=summary, held_s=held)
        return Done(summary, answered, space_id=space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.decisions.examples import example_approval  # noqa: PLC0415 - examples raise cards

        card = await example_approval(session)
        return cls(decision_id=card.id, version=card.version, answer=ApproveAnswer(approved=True))


class DismissDecision(Command[DecisionView]):
    """
    Dismiss a card: nothing runs, and its matter isn't raised again until something material changed.

    One whose kind `stays` is left for later instead: it keeps its place in the Inbox, under No rush.
    """

    command = "decisions.dismiss"
    decision_id: UUID
    version: Version

    async def apply(self, session: AsyncSession) -> Done[DecisionView]:
        row, card = await open_card(session, self.decision_id, self.version)
        if get_kind(row.kind).stays:
            await leave_for_later(session, row)
            view = card_view(row, await database_now(session))
            return Done(f"Later: {card.payload.title}", view, space_id=await item_space(session, row.item_id))
        kind = get_kind(row.kind)
        if isinstance(kind, ApprovalKind) and kind.guarded:
            # As when it expires: what you didn't approve is a no (features §9)
            await run_answer(session, row, ApproveAnswer(approved=False), await database_now(session))
        await close(session, row, DecisionState.DISMISSED, None)
        view = card_view(row, await database_now(session))
        return Done(f"Dismissed: {card.payload.title}", view, space_id=await item_space(session, row.item_id))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.decisions.examples import example_question, raised  # noqa: PLC0415 - examples raise cards

        card = await raised(session, await example_question(session))
        return cls(decision_id=card.id, version=card.version)


async def answer_card(
    session: AsyncSession, client: SecretsClient, decision_id: UUID, version: Version, answer: Answer
) -> Executed[Answered]:
    """Your answer, from the app: by its kind when it reaches outside Jess first (`carry_out`), else at once."""
    row, card = await open_card(session, decision_id, version)
    if error := answer_error(card.payload, answer):
        raise InvalidAnswerError(error)
    if (done := await get_kind(row.kind).carry_out(session, client, card, answer)) is not None:
        return done
    command = AnswerDecision(decision_id=decision_id, version=version, answer=answer)
    return await execute(session, command, actor=Actor.YOU)
