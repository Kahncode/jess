"""
The first run of a routine you asked for in a chat (features §10, D93): a card shows what it gave, and your yes turns it on.

One you made in the app goes on by itself once its try worked, as any routine: you were looking at it.
"""

import re
import textwrap
from typing import Any
from uuid import UUID

from sqlalchemy import Text, cast, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import ApprovalKind, register_kind
from jess.commands.decisions.templates import ApprovePayload, Fact
from jess.commands.layer import Command
from jess.commands.proposals.asking import propose
from jess.commands.routines.read import RoutineRunView, ShownPart, routine_run
from jess.commands.routines.rows import routine_of
from jess.commands.runs.routines import TurnOnRoutine, is_on
from jess.db.routine_models import MadeRoutine, RoutineRun
from jess.db.time_models import Routine, Run

_LONG, _MOST = 200, 18
_MARKER = re.compile(r"\{\{\w+:\s*([^}]*)\}\}")
_NOTHING = "Nothing this time"


class FirstRunKind(ApprovalKind):
    name = "routines.first_run"
    own_times = ("expires_at",)
    undated = "It stays off until you say yes, whenever that is"

    def describe(self, action: Command[Any]) -> ApprovePayload:
        return self.describe_for(action, None)

    def describe_for(self, action: Command[Any], about: dict[str, Any] | None) -> ApprovePayload:
        if not isinstance(action, TurnOnRoutine):
            msg = f"{self.name} turns a routine on"
            raise TypeError(msg)
        said = about or {"name": action.name, "facts": []}
        facts = [Fact(label=label, value=value) for label, value in said["facts"]]
        title = f'"{said["name"]}" ran once. Turn it on?'
        return ApprovePayload(title=title, facts=facts, yes_label="Turn it on", no_label="Not yet")


FIRST_RUN = register_kind(FirstRunKind())


async def show_first_run(session: AsyncSession, run_id: UUID) -> None:
    """Raise its card, once the run and each of its parts ended. Nothing for a routine you made, or one that is on."""
    query = (
        select(MadeRoutine)
        .join(RoutineRun, RoutineRun.routine_id == MadeRoutine.id)
        .join(Run, Run.id == RoutineRun.run_id)
        .where(RoutineRun.run_id == run_id, MadeRoutine.asked, Run.trigger == "test_fire", Run.status == "finished")
        .where(Run.result != "failed")
    )
    routine = (await session.execute(query)).scalar_one_or_none()
    if routine is None or await is_on(session, routine_of(routine.id)):
        return
    run = await routine_run(session, run_id)
    if any(each.state in {"working", "waiting"} for each in run.parts):
        return
    action = TurnOnRoutine(name=routine_of(routine.id), run_id=run_id)
    why = {"name": routine.name, "facts": _gave(run)}
    await propose(session, FIRST_RUN, action, str(run_id), why)


async def show_first_runs(session: AsyncSession) -> None:
    """Those whose last part was cut short before it could show them."""
    on = exists().where(Routine.name == func.concat("routines.r", func.replace(cast(MadeRoutine.id, Text), "-", "")))
    query = (
        select(RoutineRun.routine_id, RoutineRun.run_id)
        .join(MadeRoutine, MadeRoutine.id == RoutineRun.routine_id)
        .where(MadeRoutine.asked, ~on)
        .order_by(RoutineRun.run_id)
    )
    # The last of each
    latest = {each.routine_id: each.run_id for each in await session.execute(query)}
    for run_id in latest.values():
        await show_first_run(session, run_id)


def _gave(run: RoutineRunView) -> list[tuple[str, str]]:
    return [(textwrap.shorten(each.name, _LONG), _said(each)) for each in run.parts[:_MOST]]


def _said(part: ShownPart) -> str:
    """Its first lines: the whole is on the routine's page."""
    if part.state == "failed":
        said = f"Didn't work: {part.problem or 'it was cut short'}"
    elif part.state == "chat":
        said = "A chat you answer, on the routine's page"
    else:
        said = _MARKER.sub(r"\1", part.text or "") or ". ".join(each.text for each in part.rows)
    return textwrap.shorten(said, _LONG, placeholder="…") or _NOTHING
