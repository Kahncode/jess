"""
An effect nobody knows the end of (tech §1.5): it was cut short once it may have reached its service.

It is never made again. A card asks you what you find there, in the action's own words, and your answer closes its line in
the journal. `settle` finds those a process left running, when it starts again.
"""

import asyncio
from datetime import UTC, datetime
from typing import Any, Literal, Self
from uuid import UUID

from sqlalchemy import exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.beside import UncertainBeside
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import (
    PAYLOAD,
    ApprovePayload,
    ConfirmAnswer,
    ConfirmPayload,
    Fact,
    Template,
)
from jess.commands.decisions.views import DecisionView, get_decision
from jess.commands.effects.actions import EFFECTS, Effect, EffectRef
from jess.commands.effects.journal import EndEffect, StartEffect
from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.db.database import Database
from jess.db.effect_models import EffectRow
from jess.db.time_models import Run
from jess.db.user import act_for_instance_user
from shared.core.logging import get_logger

_MATTER = "effect.uncertain:"
_TITLE, _FACT = 120, 200
_TRY_AGAIN_SECONDS = 5


class NotUncertainError(CommandError):
    code = "not_uncertain"

    def __init__(self) -> None:
        super().__init__("I know already how this ended")


class SettleEffect(Command[None]):
    """What you found: it was made, or it wasn't."""

    command = "effects.settle"
    effect_id: UUID
    happened: bool

    async def apply(self, session: AsyncSession) -> Done[None]:
        state = "done" if self.happened else "failed"
        settled = (
            update(EffectRow)
            .where(EffectRow.id == self.effect_id, EffectRow.state == "uncertain")
            .values(state=state)
            .returning(EffectRow.title, EffectRow.action, EffectRow.space_id)
        )
        if (row := (await session.execute(settled)).first()) is None:
            raise NotUncertainError
        effect = EFFECTS.get(row.action)
        said = (effect.happened if self.happened else effect.did_not) if effect else state
        return Done(f"{said}: {row.title}", None, space_id=row.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.effects.examples import example_yes  # noqa: PLC0415 - examples use the commands

        started = StartEffect(effect_id=await example_yes(session))
        await execute(session, started, actor=Actor.JESS)
        cut = EndEffect(effect_id=started.effect_id, state="uncertain")
        await execute(session, cut, actor=Actor.JESS)
        return cls(effect_id=started.effect_id, happened=True)


class UncertainKind(DecisionKind):
    name = "effects.uncertain"
    template = Template.CONFIRM
    undated = "It happened or not already: waiting changes nothing"

    # Dismissed, it waits: only you can tell
    stays = True

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        effect_id = UUID(card.matter_key.removeprefix(_MATTER))
        return SettleEffect(effect_id=effect_id, happened=isinstance(answer, ConfirmAnswer) and answer.confirmed)

    async def beside(self, session: AsyncSession, card: DecisionView) -> UncertainBeside | None:
        row = await session.get(EffectRow, UUID(card.matter_key.removeprefix(_MATTER)))
        if row is None:
            return None
        facts = [Fact(label="What", value=row.title[:_FACT])]
        if row.decision_id is not None:
            asked = PAYLOAD.validate_python((await get_decision(session, row.decision_id)).payload)
            facts = asked.facts if isinstance(asked, ApprovePayload) else facts
        effect = _built(row)
        return UncertainBeside(
            started_at=row.started_at,
            approved=row.decision_id is not None,
            facts=facts,
            page=None if effect is None else await effect.page(session),
        )


KIND = register_kind(UncertainKind())


def _built(row: EffectRow) -> Effect | None:
    """None: its action is no longer known."""
    return EffectRef(action=row.action, arguments=row.arguments).build() if row.action in EFFECTS else None


def matter_of(effect_id: UUID) -> str:
    return f"{_MATTER}{effect_id}"


async def ask_what_happened(session: AsyncSession, row: EffectRow) -> None:
    effect = _built(row)
    payload = ConfirmPayload(
        title=effect.unsure() if effect else f"I can't tell if this happened: {row.title}"[:_TITLE],
        line="I was cut off while doing it. Check for yourself: I won't do it twice.",
        yes_label=effect.happened if effect else "It was done",
        no_label=effect.did_not if effect else "It wasn't",
    )
    card = RaiseDecision(kind=KIND.name, matter_key=matter_of(row.id), payload=payload)
    await execute(session, card, actor=Actor.JESS)


async def settle(session: AsyncSession, process: Literal["api", "worker"], up_since: datetime) -> None:
    """
    What this process left when it last ended: running then, an effect is uncertain now. What waited is queued again.

    A chat's turns run in the API, everything else in the worker.
    """
    from jess.commands.effects.doing import carry_out, end  # noqa: PLC0415 - which asks what happened with this module
    from jess.commands.effects.looking import can_look, look_for  # noqa: PLC0415
    from jess.jobs import defer, defer_at  # noqa: PLC0415

    in_chat = exists().where(Run.id == EffectRow.run_id, Run.chat_id.is_not(None)) & (
        EffectRow.allowed_by != "approval"
    )
    mine = in_chat if process == "api" else ~in_chat
    cut = select(EffectRow).where(EffectRow.state == "running", EffectRow.started_at < up_since, mine)
    for row in (await session.execute(cut.order_by(EffectRow.id))).scalars().all():
        if can_look(row.action):
            await defer(session, look_for, effect_id=str(row.id))
        else:
            await end(session, row.id, "uncertain", "I was cut off while doing it")
    if process == "worker":
        waiting = select(EffectRow).where(EffectRow.state == "waiting", EffectRow.not_before < up_since)
        for row in (await session.execute(waiting.order_by(EffectRow.id))).scalars().all():
            # Twice does no harm: it starts once
            await defer_at(session, row.not_before, carry_out, effect_id=str(row.id))


async def settle_at_start(database: Database, process: Literal["api", "worker"]) -> None:
    """Until it could, as an update holds writes back until it is found healthy (`jess.db.pause`)."""
    up_since = datetime.now(UTC)
    while True:
        try:
            async with database.transaction() as session:
                if await act_for_instance_user(session) is not None:
                    await settle(session, process, up_since)
        except Exception as error:  # noqa: BLE001 - an outage or an update must not leave one running for good
            get_logger().warning("The effects cut short could not be settled yet", error=repr(error))
            await asyncio.sleep(_TRY_AGAIN_SECONDS)
        else:
            return
