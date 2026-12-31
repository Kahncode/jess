"""
Example kinds of card, for the commands' examples (`Command.example`): registered only when an example runs.

A choose card sets an item's priority; an approval drops an item.
"""

from datetime import timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import AnyAnswer, ApprovalKind, CardWords, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseApproval, RaiseDecision, approval
from jess.commands.decisions.templates import ApprovePayload, ChooseAnswer, ChoosePayload, Fact, Option, Template
from jess.commands.decisions.views import DecisionView, database_now
from jess.commands.items.change import ChangeItem
from jess.commands.items.common import Priority
from jess.commands.items.create import example_item
from jess.commands.items.lifecycle import Drop
from jess.commands.layer import Actor, Command, execute


class ExamplePriority(DecisionKind):
    name = "examples.priority"
    template = Template.CHOOSE
    words = CardWords.ITEMS
    undated = "An example"

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        if not isinstance(answer, ChooseAnswer) or card.item_id is None:
            return None
        return ChangeItem(item_id=card.item_id, priority=Priority(answer.option))


class ExampleDrop(ApprovalKind):
    name = "examples.drop"
    words = CardWords.ITEMS
    undated = "An example"

    def describe(self, action: Command[Any]) -> ApprovePayload:
        if not isinstance(action, Drop):
            msg = f"{self.name} approves dropping an item"
            raise TypeError(msg)
        facts = [Fact(label="Item", value=str(action.item_id))]
        return ApprovePayload(title="Drop this item", facts=facts, yes_label="Drop it", no_label="Don't drop")


def register_examples() -> tuple[ExamplePriority, ExampleDrop]:
    return register_kind(ExamplePriority()), register_kind(ExampleDrop())


async def example_question(session: AsyncSession) -> RaiseDecision:
    register_examples()
    item = await example_item(session, "Renew the passport")
    options = [Option(key="urgent", label="Urgent", suggested=True), Option(key="low", label="Low")]
    payload = ChoosePayload(title="How urgent is the passport?", line="It expires in **March**.", options=options)
    return RaiseDecision(kind=ExamplePriority.name, matter_key=f"priority:{item.id}", payload=payload, item_id=item.id)


async def example_approval_command(session: AsyncSession, *, expired: bool = False) -> RaiseApproval:
    _, drop = register_examples()
    item = await example_item(session, "Old errand")
    expires_at = await database_now(session) + (timedelta(minutes=-1) if expired else timedelta(days=1))
    return approval(drop, Drop(item_id=item.id), matter_key=f"drop:{item.id}", expires_at=expires_at, item_id=item.id)


async def example_approval(session: AsyncSession, *, expired: bool = False) -> DecisionView:
    """An approval to drop a new item, raised."""
    return await raised(session, await example_approval_command(session, expired=expired))


async def raised(session: AsyncSession, command: RaiseDecision | RaiseApproval) -> DecisionView:
    """Raise a card for a new matter, which always is."""
    card = (await execute(session, command, actor=Actor.JESS)).value
    if card is None:
        msg = "A new matter is always raised"
        raise RuntimeError(msg)
    return card
