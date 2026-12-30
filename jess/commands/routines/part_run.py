"""
The run of a part of your own, in a routine you don't answer (tech §3.13).

Your words are what it is asked, and it ends in a few lines.

It has the tools of a chat, without what changes a routine, and the limits of a run nobody watches: what it finds in
other people's words can't act without a card, and it stops at a spending limit. A question of its ends it, and your
answer starts it again from there. What it said is its run's output, which is what the routine shows.
"""

from dataclasses import replace
from uuid import UUID

from pydantic import BaseModel, field_validator
from sqlalchemy import select, update

from jess.assistant import assistant_name
from jess.commands.calendars.days import zone_or_utc
from jess.commands.decisions.views import database_now
from jess.commands.models.roles import Role
from jess.commands.routines.rows import routine_of
from jess.commands.routines.told import what_to_do
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.parking import Parked
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.routine_models import RoutineRun, RoutineRunPart
from jess.outside.markers import unmarked
from jess.settings import get_settings

_STATE = "routine_run_part"
_NOTHING = "Nothing to say"


class PartSaid(BaseModel):
    # What the user reads, in a few lines of Markdown. Empty: there is nothing to say
    text: str

    @field_validator("text")
    @classmethod
    def _markers_can_be_read(cls, text: str) -> str:
        from jess.agents.markers import broken_markers  # noqa: PLC0415 - the agents use the commands

        if broken := broken_markers(text):
            msg = f"These markers can't be read: {', '.join(broken)}"
            raise ValueError(msg)
        return text


def outcome_of(said: PartSaid) -> Outcome:
    text = unmarked(said.text).strip()
    return Outcome(result=RunResult.DELIVER if text else RunResult.SILENT, output=text or _NOTHING)


@agent_job(name="routines.part_run")
async def run_part(held: HeldRun) -> Outcome | Parked:
    from jess.agents.background import AgentTask, in_background  # noqa: PLC0415 - the agents use the commands
    from jess.agents.prompts import prompt  # noqa: PLC0415

    goes_on = None if held.state is None else UUID(held.state[_STATE])
    async with held.record.transaction() as session:
        if goes_on is not None:
            # From your answer on, this run is the part's
            taken = update(RoutineRunPart).where(RoutineRunPart.id == goes_on)
            await session.execute(taken.values(part_run_id=held.id))
        mine = select(RoutineRunPart, RoutineRun.routine_id).join(
            RoutineRun, RoutineRun.run_id == RoutineRunPart.run_id
        )
        shown, routine_id = (await session.execute(mine.where(RoutineRunPart.part_run_id == held.id))).one()
        now = (await database_now(session)).astimezone(zone := await zone_or_utc(session))
        told = f"It is {now:%A %Y-%m-%d %H:%M}, {zone.key}.\n\n{await what_to_do(session, shown)}"
        stable = prompt("routine-part", await assistant_name(session, get_settings().data.root))
    # What it costs is the routine's, as is its limit
    held.routine = routine_of(routine_id)
    ended = await in_background(held, AgentTask(Role.CHAT, stable, told, PartSaid, outcome_of))
    return replace(ended, state={**ended.state, _STATE: str(shown.id)}) if isinstance(ended, Parked) else ended
