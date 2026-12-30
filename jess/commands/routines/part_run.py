"""
The run of one part of a routine: your own words or a skill, in a routine you don't answer, or a script (tech §3.13).

Your words, or the skill, are what it is asked, with what the parts before it found, and it ends in a few lines. A script
is run as it is, with no model (`script_part`). The end of each starts the next.

It has the tools of a chat, without what changes a routine, and the limits of a run nobody watches: what it finds in
other people's words can't act without a card, and it stops at a spending limit. A question of its ends it, and your
answer starts it again from there. What it said is its run's output, which is what the routine shows.
"""

import json
from collections.abc import Awaitable, Callable
from dataclasses import replace
from uuid import UUID

from pydantic import BaseModel, field_validator
from sqlalchemy import select, update

from jess.assistant import assistant_name
from jess.commands.calendars.days import zone_or_utc
from jess.commands.decisions.views import database_now
from jess.commands.layer import CommandError
from jess.commands.models.roles import Role
from jess.commands.routines.chaining import start_next
from jess.commands.routines.found import found_before
from jess.commands.routines.rows import routine_of
from jess.commands.routines.told import what_to_do
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun, finish_in
from jess.commands.runs.parking import Parked
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.fencing import RunStoppedError
from jess.db.pause import JessIsUpdatingError
from jess.db.routine_models import RoutineRun, RoutineRunPart
from jess.outside.markers import unmarked
from jess.settings import get_settings
from shared.core.logging import get_logger

_STATE = "routine_run_part"
_NOTHING = "Nothing to say"


class SkillNotReadError(CommandError):
    code = "skill_not_read"

    def __init__(self, name: str, why: str) -> None:
        super().__init__(f"I couldn't follow the skill {name}. {why}".strip())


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
async def run_part(held: HeldRun) -> Outcome | Parked | None:
    from jess.commands.routines.script_part import run_script  # noqa: PLC0415 - the tools use the commands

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
    # What it costs is the routine's, as is its limit
    held.routine = routine_of(routine_id)
    ended = await _ended(held, shown, _with_a_model if shown.script is None else run_script)
    if isinstance(ended, Parked):
        return replace(ended, state={**ended.state, _STATE: str(shown.id)})
    async with held.record.transaction() as session:
        await finish_in(session, held, ended)
        await start_next(session, shown.run_id)
    return None


async def _ended(
    held: HeldRun, shown: RoutineRunPart, run: Callable[[HeldRun, RoutineRunPart], Awaitable[Outcome | Parked]]
) -> Outcome | Parked:
    """However it ends, the parts after it go on."""
    try:
        return await run(held, shown)
    except RunStoppedError, JessIsUpdatingError:
        raise
    except CommandError as error:
        return Outcome(result=RunResult.FAILED, output=str(error))
    except Exception as error:  # noqa: BLE001 - whatever stops it is how the part ended
        get_logger().exception("A part of a routine failed", part=shown.name, run=str(held.id))
        return Outcome(result=RunResult.FAILED, output=type(error).__name__)


async def _with_a_model(held: HeldRun, shown: RoutineRunPart) -> Outcome | Parked:
    from jess.agents.background import AgentTask, in_background  # noqa: PLC0415 - the agents use the commands
    from jess.agents.prompts import prompt  # noqa: PLC0415

    async with held.record.transaction() as session:
        now = (await database_now(session)).astimezone(zone := await zone_or_utc(session))
        told = f"It is {now:%A %Y-%m-%d %H:%M}, {zone.key}.\n\n{await what_to_do(session, shown)}"
        stable = prompt("routine-part", await assistant_name(session, get_settings().data.root))
    if held.state is None:
        # From an answer on, it has read them
        told = "\n\n".join([told, *await _skill(held, shown), *await _found(held, shown)])
    return await in_background(held, AgentTask(Role.CHAT, stable, told, PartSaid, outcome_of))


async def _skill(held: HeldRun, shown: RoutineRunPart) -> list[str]:
    """Read as a run reads one, so its example is checked first, and what it did counts for the skill."""
    from jess.tools.executor import call_tool  # noqa: PLC0415 - as above

    if shown.skill is None:
        return []
    read = await call_tool(held, "skills_read", {"name": shown.skill})
    if read.status != "done":
        raise SkillNotReadError(shown.skill, str(read.content.get("detail", "")))
    return [f"# The skill\n\n{json.dumps(read.content, ensure_ascii=False)}"]


async def _found(held: HeldRun, shown: RoutineRunPart) -> list[str]:
    """What the parts before it found, its words from outside marked or held back, as any tool's."""
    from jess.outside.gate import Gate  # noqa: PLC0415 - as above
    from jess.tools.loaded import loaded_in, record_sources  # noqa: PLC0415

    async with held.record.transaction() as session:
        found = await found_before(session, shown.run_id, shown.position)
    if not found.parts:
        return []
    loaded = loaded_in(found)
    told = await Gate(held).answer(found, loaded.items, loaded.whole)
    loaded.untrusted |= told.untrusted
    async with held.record.transaction() as session:
        await record_sources(session, held.id, loaded)
    return [f"# What came before this part\n\n{json.dumps(told.content['parts'], ensure_ascii=False)}"]
