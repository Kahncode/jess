"""From your words to typed rules (tech §3.11, §4.2): one typed call, no tool. What no rule says is given back, to ask."""

from collections.abc import Sequence
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.brain.in_runs import plain
from jess.commands.costs.ledger import Purpose
from jess.commands.models.roles import Role
from jess.commands.runs.leases import HeldRun
from jess.commands.time_off.rules import TimeOffRules
from jess.db.routine_models import MadeRoutine
from jess.db.user import require_user
from jess.outside.markers import marked, new_mark
from jess.settings import get_settings

PROMPT = "time-off-rules"


class Understood(BaseModel):
    """`left_out`: the parts of the words that no rule says, word for word."""

    model_config = ConfigDict(extra="forbid")
    rules: TimeOffRules
    left_out: Annotated[list[str], Field(max_length=10)] = []


async def routine_names(session: AsyncSession) -> dict[str, str]:
    """By id."""
    query = select(MadeRoutine.id, MadeRoutine.name).order_by(MadeRoutine.name, MadeRoutine.id)
    return {str(each.id): each.name for each in await session.execute(query)}


async def understand(held: HeldRun, words: Sequence[str], so_far: TimeOffRules | None) -> Understood:
    """`words`: the oldest first. `so_far`: the rules they change."""
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415
    from jess.ai.client import ModelCalls  # noqa: PLC0415

    async with held.record.transaction() as session:
        name, user_id = await assistant_name(session, get_settings().data.root), await require_user(session)
        routines = await routine_names(session)
    model = await ModelCalls(held.record.database, held.client).model(user_id, Purpose(Role.PLANNING, run_id=held.id))
    mark = new_mark()
    told = [
        "Their routines:\n" + ("\n".join(f"{key}: {marked(each, mark)}" for key, each in routines.items()) or "None"),
        f"The rules so far: {so_far.model_dump_json() if so_far else 'none'}",
        "What they said:\n" + "\n".join(marked(each, mark) for each in words),
    ]

    def problem(answer: Understood) -> str | None:
        return wrong_with(answer, words, routines)

    return await structured(model, prompt(PROMPT, name), "\n\n".join(told), Understood, problem)


def wrong_with(answer: Understood, words: Sequence[str], routines: dict[str, str]) -> str | None:
    """In words for the model."""
    named = {str(each) for each in (*answer.rules.routines.paused, *answer.rules.routines.running)}
    if unknown := named - routines.keys():
        return f"These are no routine's id: {', '.join(sorted(unknown))}"
    said = plain(" ".join(words))
    if made_up := [each for each in answer.left_out if plain(each) not in said]:
        return f"Copy what you leave out word for word. They didn't say: {'; '.join(made_up)}"
    return None
