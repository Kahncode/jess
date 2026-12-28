"""An answer a task was waiting for (features §3): it waits no more, and a card asks you to see what came."""

from typing import Any, Self
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ConfirmAnswer, ConfirmPayload, Template
from jess.commands.decisions.views import DecisionView
from jess.commands.items.common import OPEN_STATUSES, Status, close_waits, get_item, quoted
from jess.commands.items.lifecycle import Complete
from jess.commands.items.waiting import SetWaiting
from jess.commands.layer import Actor, Command, Done, execute
from jess.db.item_models import Item, ItemEvent, WaitingOn

_TITLE = 120


class AnswerKind(DecisionKind):
    name = "mail.answer_came"
    template = Template.CONFIRM
    undated = "They answered: what you waited for came"

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        done = isinstance(answer, ConfirmAnswer) and answer.confirmed
        return Complete(item_id=card.item_id) if done and card.item_id is not None else None

    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:  # noqa: ARG002
        done = isinstance(answer, ConfirmAnswer) and answer.confirmed
        return None if done else "It stays on your list"


KIND = register_kind(AnswerKind())


class EndWait(Command[None]):
    """Its status is again what it was before the wait."""

    command = "mail.end_wait"
    wait_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        query = select(WaitingOn).where(WaitingOn.id == self.wait_id, WaitingOn.closed_at.is_(None)).with_for_update()
        wait = (await session.execute(query)).scalar_one_or_none()
        if wait is None:
            return Done("It wasn't waited for any more", None)
        item = await get_item(session, wait.item_id)
        status = await _before(session, item.id)
        await close_waits(session, [item.id])
        await session.execute(update(Item).where(Item.id == item.id).values(status=status))
        payload = ConfirmPayload(
            title=f"{wait.who} answered"[:_TITLE],
            line=f"You were waiting for this: {wait.what}. Is {quoted(item.title)} done with that?",
            yes_label="Done",
            no_label="Keep it open",
        )
        key = f"mail.answer:{wait.id}"
        await RaiseDecision(
            kind=KIND.name, matter_key=key, material=str(wait.id), payload=payload, item_id=item.id
        ).apply(session)
        return Done(f"{wait.who} answered: {quoted(item.title)} waits no more", None, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        waiting = await SetWaiting.example(session)
        await execute(session, waiting, actor=Actor.YOU)
        query = select(WaitingOn.id).where(WaitingOn.item_id == waiting.item_id)
        return cls(wait_id=(await session.execute(query)).scalar_one())


async def _before(session: AsyncSession, item_id: UUID) -> Status:
    query = select(ItemEvent.from_status).where(ItemEvent.item_id == item_id, ItemEvent.to_status == Status.WAITING)
    last = (await session.execute(query.order_by(ItemEvent.id.desc()).limit(1))).scalar_one_or_none()
    return Status(last) if last in OPEN_STATUSES and last != Status.WAITING else Status.NOT_STARTED
