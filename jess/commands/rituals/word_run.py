"""
Wording a ritual (tech §3.13, §4.2): one typed answer of a model, the ritual's first lines, from the rows alone.

A run with no tools. What no row says is refused (`facts`). Rows that hold someone else's words are checked and marked
first. When it fails, for want of a model, at a spending limit or for any other reason, the ritual keeps its rows and has
no lines.
"""

from typing import Annotated, Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, StringConstraints
from pydantic_ai.models import Model
from sqlalchemy import select, update

from jess.assistant import assistant_name
from jess.commands.calendars.days import zone_or_utc
from jess.commands.costs.ledger import Purpose
from jess.commands.models.roles import Role
from jess.commands.rituals.facts import PartToWord, RowsToWord, made_up
from jess.commands.rituals.kinds import PartRow
from jess.commands.rituals.rows import routine_of
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.ritual_models import RitualRun, RitualRunPart
from jess.settings import get_settings

_Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


class Worded(BaseModel):
    lines: Annotated[list[_Line], Field(min_length=1, max_length=4)]


@agent_job(name="rituals.word_run")
async def word_rows(held: HeldRun) -> Outcome:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.ai.client import ModelCalls  # noqa: PLC0415
    from jess.ai.failures import ModelCallError  # noqa: PLC0415
    from jess.outside.gate import Gate  # noqa: PLC0415

    ritual, rows = await _read(held)
    held.routine = routine_of(ritual.ritual_id)
    user_id = held.record.user_id
    assert user_id is not None  # noqa: S101 - a run is someone's
    async with held.record.transaction() as session:
        told = prompt("ritual-lines", await assistant_name(session, get_settings().data.root))
    try:
        shown = await Gate(held).answer(rows, ())
        purpose = Purpose(Role.SUMMARIES, routine=held.routine, run_id=held.id)
        model = await ModelCalls(held.record.database, held.client).model(user_id, purpose)
        worded = await first_lines(model, told, RowsToWord.model_validate(shown.content))
    except ModelCallError as error:
        return Outcome(result=RunResult.FAILED, output=f"Shown without its first lines: {error}")
    async with held.work().transaction() as session:
        await session.execute(update(RitualRun).where(RitualRun.run_id == ritual.run_id).values(lines=worded.lines))
    return Outcome(result=RunResult.DELIVER, output="Worded")


async def first_lines(model: Model, instructions: str, told: RowsToWord) -> Worded:
    """Asked again once for what no row says; then a `ModelCallError`."""
    from jess.agents.markers import broken_markers  # noqa: PLC0415 - as above
    from jess.agents.structured import structured  # noqa: PLC0415

    def problem(said: Worded) -> str | None:
        text = "\n".join(said.lines)
        if broken := broken_markers(text):
            return f"These can't be read: {broken}"
        return f"No row says these: {wrong}" if (wrong := made_up(text, told)) else None

    return await structured(model, instructions, told.text, Worded, problem)


async def _read(held: HeldRun) -> tuple[RitualRun, RowsToWord]:
    async with held.record.transaction() as session:
        ritual = (await session.execute(select(RitualRun).where(RitualRun.wording_run_id == held.id))).scalar_one()
        query = select(RitualRunPart).where(RitualRunPart.run_id == ritual.run_id, RitualRunPart.state == "shown")
        parts = (await session.execute(query.order_by(RitualRunPart.position))).scalars().all()
        zone = await zone_or_utc(session)
    # Each part's name is its kind's, and the ritual's is yours
    said = [PartToWord(part=each.name, rows=[_here(row, zone) for row in each.rows]) for each in parts]
    now = ritual.created_at.astimezone(zone).replace(tzinfo=None, microsecond=0)
    return ritual, RowsToWord(ritual=ritual.name, now=now, parts=said)


def _here(kept: dict[str, Any], zone: ZoneInfo) -> PartRow:
    row = PartRow.model_validate(kept)
    times = {"at": row.at, "ends_at": row.ends_at}
    here = {name: at.astimezone(zone).replace(tzinfo=None) for name, at in times.items() if at is not None}
    return row.model_copy(update=here)
