"""The one card of a task Jess couldn't finish (features §9): try again, take it back, or leave it for later."""

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import close
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.task_work import WorkBeside
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionState, DecisionView
from jess.commands.items.change import ChangeItem
from jess.commands.items.common import Owner, get_item
from jess.commands.items.waiting import SetAside
from jess.commands.layer import Command
from jess.commands.runs.cards import as_markdown
from jess.commands.runs.questions import asked_by
from jess.db.item_work_models import ItemWork
from jess.db.models import Decision
from jess.db.notification_models import NotificationKind

STUCK = "items.stuck"
_AGAIN, _MINE, _LATER = "again", "mine", "later"
_TITLE = 80


def _matter(item_id: UUID) -> str:
    return f"{STUCK}:{item_id}"


class ItemStuck(DecisionKind):
    name = STUCK
    template = Template.CHOOSE
    undated = "The task has its own date, and nothing more is lost while it waits"
    notifies = NotificationKind.DECISION

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        from jess.commands.item_work.commands import StartWork  # noqa: PLC0415 - which closes these cards

        item_id = UUID(card.matter_key.partition(":")[2])
        match answer:
            case ChooseAnswer(option="again"):
                return StartWork(item_id=item_id, again=True)
            case ChooseAnswer(option="mine"):
                return ChangeItem(item_id=item_id, owner=Owner.YOU)
            case ChooseAnswer(option="later"):
                return SetAside(item_id=item_id)
            case _:
                return None

    async def beside(self, session: AsyncSession, card: DecisionView) -> WorkBeside | None:
        from jess.commands.item_work.views import work_beside  # noqa: PLC0415 - which reads what these cards close

        return await work_beside(session, UUID(card.matter_key.partition(":")[2]), "stuck")


register_kind(ItemStuck())


async def stuck(session: AsyncSession, work: ItemWork, why: str) -> RaiseDecision:
    """The command that raises it, once per piece of work and run."""
    item = await get_item(session, work.item_id)
    title = item.title if len(item.title) <= _TITLE else f"{item.title[: _TITLE - 1]}…"
    again = Option(key=_AGAIN, label="Try again")
    if work.prepares:
        said, options = f'I couldn\'t prepare "{title}"', [again, Option(key=_MINE, label="Leave it to me")]
    else:
        said = f'I couldn\'t finish "{title}"'
        options = [Option(key=_MINE, label="Give it back to me"), again, Option(key=_LATER, label="Leave it for later")]
    payload = ChoosePayload(title=said, line=as_markdown(why), options=options)
    return RaiseDecision(
        kind=STUCK, matter_key=_matter(item.id), material=f"{work.id}:{work.run_id}", payload=payload, item_id=item.id
    )


async def close_cards(session: AsyncSession, item_id: UUID, run_id: UUID | None) -> None:
    """What the work asked and nobody answered, in a change set under way: it no longer waits."""
    of_it = Decision.matter_key == _matter(item_id)
    if run_id is not None:
        of_it |= asked_by(run_id)
    query = select(Decision).where(of_it, Decision.state == DecisionState.OPEN).with_for_update()
    for card in (await session.execute(query)).scalars().all():
        await close(session, card, DecisionState.DISMISSED, None)
