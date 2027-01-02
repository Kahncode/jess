"""
Trying a part of your own before you save it (features §10): what it would give, with nothing changed.

An agent's run with your words as they are typed, and only the tools that read (`jess.tools.grants`): no command is let
through, so it keeps, plans, asks and sends nothing. What it cost is kept, as for any run.
"""

from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.brain.marks import places
from jess.commands.brain.page import Page
from jess.commands.brain.pages import read_content
from jess.commands.brain.recorded import settle
from jess.commands.decisions.views import database_now
from jess.commands.models.roles import Role
from jess.commands.routines.part_run import PartSaid, outcome_of
from jess.commands.routines.read import PartState, RoutineRunNotFoundError, of_run
from jess.commands.routines.rows import page_id_of
from jess.commands.routines.spec import OwnPart
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind
from jess.commands.runs.parking import Parked
from jess.commands.runs.registry import Outcome
from jess.commands.zones import zone_or_utc
from jess.db.time_models import Run
from jess.settings import get_settings

_TRIGGER = "part_try"
_PART = "part"


class TriedPart(BaseModel):
    run_id: UUID
    # `working` until it ended, then `shown`, `nothing`, `failed` or `stopped`
    state: PartState
    # What it would say: Markdown, its dates, times and amounts as markers
    text: str | None
    # Why it failed
    problem: str | None


async def try_part(session: AsyncSession, part: OwnPart) -> TriedPart:
    """Start it. Refused, as saving it would be, when its page isn't there or has no place marked."""
    from jess.tools.grants import grants_for  # noqa: PLC0415 - tools use the commands

    if part.kept_on is not None:
        await settle(session)
        await page_id_of(session, part.kept_on)
    state = {_PART: part.model_dump(mode="json")}
    new = NewRun(RunKind.AGENT, _TRIGGER, grants=grants_for(RunKind.AGENT, _TRIGGER), state=state)
    return TriedPart(run_id=await queue_run(session, try_run, new), state="working", text=None, problem=None)


async def tried_part(session: AsyncSession, run_id: UUID) -> TriedPart:
    query = select(Run).where(Run.id == run_id, Run.trigger == _TRIGGER).execution_options(populate_existing=True)
    if (run := (await session.execute(query)).scalar_one_or_none()) is None:
        raise RoutineRunNotFoundError
    state = of_run(run)
    return TriedPart(
        run_id=run.id,
        state=state,
        text=run.output if state == "shown" else None,
        problem=run.output if state == "failed" else None,
    )


async def _what_to_try(session: AsyncSession, part: OwnPart) -> str:
    said = f'# The part "{part.name}"\n\nWhat the user wants, in their words:\n\n{part.words}'
    if part.kept_on is None:
        return f"{said}\n\nIt isn't kept on a page."
    marked = places(Page.read(await read_content(session, part.kept_on.page) or b""))
    listed = "\n".join(f"- {name}" for name in marked) or "- one line"
    return f"{said}\n\nOnce saved, what comes out of it would be kept on a page, as:\n\n{listed}"


@agent_job(name="routines.try_run")
async def try_run(held: HeldRun) -> Outcome | Parked:
    from jess.agents.background import AgentTask, in_background  # noqa: PLC0415 - the agents use the commands
    from jess.agents.prompts import prompt  # noqa: PLC0415

    assert held.state is not None  # noqa: S101 - `try_part` gives it
    part = OwnPart.model_validate(held.state[_PART])
    # Its state is what to try, not an answer to go on from
    held.state = None
    async with held.record.transaction() as session:
        now = (await database_now(session)).astimezone(zone := await zone_or_utc(session))
        told = f"It is {now:%A %Y-%m-%d %H:%M}, {zone.key}.\n\n{await _what_to_try(session, part)}"
        name = await assistant_name(session, get_settings().data.root)
    stable = f"{prompt('routine-part', name)}\n\n{prompt('routine-try', name)}"
    return await in_background(held, AgentTask(Role.CHAT, stable, told, PartSaid, outcome_of, parks=False))
