"""An effect for the commands' examples (`Command.example`): registered only when an example runs. It does nothing."""

import uuid
from typing import Any, ClassVar
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.templates import Fact
from jess.commands.decisions.views import DecisionView
from jess.commands.effects.actions import OWN, Declared, Doing, Effect, TargetState, register_effect
from jess.commands.layer import Actor, execute
from jess.commands.spaces import CreateSpace
from jess.db.models import Space
from shared.sign_in_contract import Provider


class ExampleEffect(Effect):
    action = "examples.wave"
    provider: ClassVar[Provider | None] = None
    does = "wave"
    happened = "It waved"
    did_not = "It didn't"
    yes_label = "Wave"
    no_label = "Don't wave"
    space_id: UUID
    at: str

    def declare(self, target: TargetState | None) -> Declared:  # noqa: ARG002
        return Declared(connection=OWN, space_id=self.space_id, target=self.at, reaches_others=True, undoable=False)

    def title(self) -> str:
        return f"Wave at {self.at}"

    def facts(self, target: TargetState | None) -> list[Fact]:  # noqa: ARG002
        return [Fact(label="At", value=self.at)]

    def for_checker(self, target: TargetState | None) -> list[Fact]:
        return self.facts(target)

    async def perform(self, doing: Doing) -> None: ...


async def example_effect(session: AsyncSession) -> ExampleEffect:
    register_effect(ExampleEffect)
    space_id = (await session.execute(select(Space.id).order_by(Space.id).limit(1))).scalar_one_or_none()
    if space_id is None:
        space_id = (await execute(session, CreateSpace(name="Street"), actor=Actor.YOU)).value.id
    # A target of its own, so that each example is a matter of its own
    return ExampleEffect(space_id=space_id, at=f"neighbour {uuid.uuid7()}")


async def example_card(session: AsyncSession) -> DecisionView:
    from jess.commands.effects.requesting import RequestEffect  # noqa: PLC0415 - whose example this module gives

    asked = await execute(session, RequestEffect.of(await example_effect(session), None), actor=Actor.JESS)
    assert asked.value.card is not None  # noqa: S101 - it reaches someone, with no rule
    return asked.value.card


async def example_approval(session: AsyncSession) -> dict[str, Any]:
    from jess.commands.effects.approving import asked_of  # noqa: PLC0415 - whose example this module gives

    card = await example_card(session)
    return (await asked_of(session, card.id)).model_dump() | {"decision_id": card.id}


async def example_yes(session: AsyncSession) -> UUID:
    """The effect that waits for its time."""
    from jess.commands.effects.approving import ApproveEffect  # noqa: PLC0415 - whose example this module gives

    yes = ApproveEffect.model_validate(await example_approval(session))
    return (await execute(session, yes, actor=Actor.YOU)).value
