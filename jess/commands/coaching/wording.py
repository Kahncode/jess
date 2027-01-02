"""
The coaching's words (features §10; tech §3.13, §4.2): one typed answer of a model, from the rows and your pages alone.

It follows the skill `coaching` and how you said to work with you, and has no tools. A line with a number, a date or a
time no row has is refused, as in the brief (`jess.commands.routines.facts`). It may ask one of the questions code
made: what a yes does, and its words, are code's.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from jess.assistant import assistant_name
from jess.commands.agreement.texts import how_to_work
from jess.commands.brain.core import core_facts
from jess.commands.coaching.trying import Try
from jess.commands.costs.ledger import Purpose
from jess.commands.models.roles import Role
from jess.commands.routines.facts import PartToWord, RowsToWord, made_up
from jess.commands.routines.kinds import PartRow
from jess.commands.runs.leases import HeldRun
from jess.commands.skills.recorded import content_of, settle
from jess.commands.skills.relying import check
from jess.commands.skills.uses import note_use
from jess.db.user import require_user
from jess.outside.markers import unmarked
from jess.settings import get_settings

SKILL = "coaching"
_Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


class Coached(BaseModel):
    lines: Annotated[list[_Line], Field(min_length=1, max_length=4)]
    # The number of the one question to ask. Null: none is worth it
    ask: int | None = None

    @property
    def text(self) -> str:
        return unmarked("\n\n".join(self.lines))


async def coach(held: HeldRun, now: datetime, rows: Sequence[PartRow], trials: Sequence[Try]) -> Coached:
    """`now` and the rows' times: where you are, without the zone. Raises a `CommandError` without its words."""
    from jess.agents.structured import structured  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.ai.client import ModelCalls  # noqa: PLC0415
    from jess.outside.gate import Gate  # noqa: PLC0415

    asks = [
        PartRow(text=f"{number}. {each.text}", untrusted=each.untrusted, note="The week it is for", on=each.week)
        for number, each in enumerate(trials, start=1)
    ]
    parts = [PartToWord(part="What the numbers show", rows=list(rows))]
    parts += [PartToWord(part="Questions you may ask", rows=asks)] if asks else []
    user_id, told = await _told(held)
    shown = await Gate(held).answer(RowsToWord(routine="Coaching", now=now, parts=parts), ())
    words = RowsToWord.model_validate(shown.content)

    purpose = Purpose(Role.SUMMARIES, routine=held.routine, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(user_id, purpose)
    return await structured(model, told, words.text, Coached, lambda said: _problem(said, words, len(trials)))


def _problem(said: Coached, words: RowsToWord, questions: int) -> str | None:
    from jess.agents.markers import broken_markers  # noqa: PLC0415 - as above

    if broken := broken_markers(said.text):
        return f"These can't be read: {broken}"
    if wrong := made_up(said.text, words):
        return f"No row says these: {wrong}"
    if said.ask is not None and not 1 <= said.ask <= questions:
        return f"There is no question {said.ask}: give the number of one, or null"
    return None


async def _told(held: HeldRun) -> tuple[UUID, str]:
    """Whose run it is, and its instructions: how to coach, how you work together, and who you are."""
    from jess.agents.prompts import prompt  # noqa: PLC0415 - as above
    from jess.tools.loaded import CORE_LOADED, Loaded, record_sources  # noqa: PLC0415 - tools use the commands

    async with held.record.transaction() as session:
        row = (await settle(session)).named(SKILL)
        name, content = row.name, content_of(row)
    await check(held, name, content)
    async with held.record.transaction() as session:
        row = (await settle(session)).named(SKILL)
        await note_use(session, held, row)
        core, working = await core_facts(session), await how_to_work(session, None)
        if core:
            await record_sources(session, held.id, Loaded(pages=dict(CORE_LOADED)))
        stable = prompt("coaching", await assistant_name(session, get_settings().data.root))
        parts = (stable, f"# The skill you follow\n\n{row.text}", working, core)
        return await require_user(session), "\n\n".join(each for each in parts if each)
