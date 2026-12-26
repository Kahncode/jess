"""
What a tool with an effect outside Jess calls: Jess makes it or asks you, as `jess.commands.effects.deciding` says.

The tool builds the effect in code, from ids and typed values, and names `RequestEffect` among its commands. It is never
given to a sub-run, which can't ask you anything.
"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from jess.commands.effects.actions import Effect
from jess.commands.effects.doing import act
from jess.outside.sources import Whose, declare
from jess.tools.registry import Call, Result


class EffectResult(BaseModel):
    """
    What became of it.

    `asked`: a card waits for the user's tap, and nothing happens before. `waiting`, `running`: it is under way already. `uncertain`: nobody knows whether it went through, so never ask for it again.
    """

    state: Literal["done", "failed", "uncertain", "asked", "waiting", "running"]
    problem: str | None = None
    decision_id: UUID | None = None


# `problem` is in code's own words: an effect never puts its target's in one
declare(EffectResult, Whose.YOURS)

_SAID = {
    "done": "Done",
    "failed": "Couldn't do it",
    "uncertain": "Can't tell whether it was done",
    "asked": "Asked",
    "waiting": "Under way already",
    "running": "Under way already",
}


async def run_effect(call: Call, effect: Effect) -> Result:
    """`DeclinedError`, which the model reads as a refusal, when you said no to it."""
    acted = await act(call.work, call.held.client, effect)
    card = acted.card.id if acted.card else None
    content = EffectResult(state=acted.state, problem=acted.problem, decision_id=card)
    return Result(f"{_SAID[acted.state]}: {acted.title}", content, card)
