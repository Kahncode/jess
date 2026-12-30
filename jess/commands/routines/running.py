"""
A routine made of parts, for the time engine (tech §3.13): when it is next, and the script of its run.

The script asks each part in turn, and keeps what each showed with the run. A built-in part gives its rows, or nothing;
one that fails says so, and the others go on. Then, in the same transaction, it queues what needs a model: a run for each
part of your own, unless you answer the routine, and one that words the rows. Whatever comes of those, the rows are there.

Those Jess ships say what they found as their run's output, for their notification (`result`), and wait for the new
times of what slipped. On a day with nothing to tell, the wrap is one line. The weekly review has a script of its own.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from typing import Any
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.planning.end_of_day import is_looking
from jess.commands.routines.hours import next_run, your_hours
from jess.commands.routines.kinds import PartKind, PartRow, part_kind
from jess.commands.routines.result import result_line
from jess.commands.routines.rows import PREFIX, list_routines
from jess.commands.routines.shipped import late_limit, own_script, quiet_line, title_of
from jess.commands.routines.spec import BuiltInPart, OwnPart, RoutinePartView, RoutineView
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.runs.registry import Kept, Outcome, Routine, RunResult, register_kept
from jess.commands.series import clock
from jess.db.fencing import RunStoppedError, fence_of
from jess.db.routine_models import RoutinePart, RoutineRun, RoutineRunPart
from jess.db.user import require_user
from shared.core.logging import get_logger


async def read_routines(session: AsyncSession) -> dict[str, Routine]:
    if not (routines := await list_routines(session)):
        return {}
    hours = await your_hours(session)
    return {
        each.runs_as: Routine(
            name=each.runs_as,
            label=f'the routine "{each.name}"',
            script=partial(run_parts, routine=each),
            next_time=partial(next_run, hours, each),
            # One you answer is read part by part: no model words it
            calls_model=not each.answered,
            late_limit=late_limit(each.shipped),
            check_in=title_of(each),
            tells_output=_tells(each),
            holds_back=is_looking if _tells(each) else None,
            empty=each.empty,
        )
        for each in routines
    }


def _tells(routine: RoutineView) -> bool:
    """Whether its notification says what it found: one that Jess ships, without a script of its own."""
    return routine.shipped is not None and own_script(routine) is None


register_kept(Kept(prefix=PREFIX, read=read_routines, gone="a routine that is gone"))


@dataclass
class Told:
    """What the parts gave so far."""

    states: list[str] = field(default_factory=list)
    rows: list[tuple[PartKind[Any], list[PartRow]]] = field(default_factory=list)

    @property
    def untrusted(self) -> bool:
        return any(row.untrusted for _, rows in self.rows for row in rows)

    def is_new(self, row: PartRow) -> bool:
        return row.link is None or all(row.link != each.link for _, rows in self.rows for each in rows)


async def run_parts(session: AsyncSession, routine: RoutineView) -> Outcome:
    fence = fence_of(session)
    assert fence is not None  # noqa: S101 - a script works for its run
    if (script := own_script(routine)) is not None:
        return await script(session, routine, fence.run_id)
    told = await show_parts(session, routine, fence.run_id)
    outcome = outcome_of(told)
    if routine.shipped is None or outcome.result is not RunResult.DELIVER:
        return outcome
    return Outcome(result=outcome.result, output=result_line(told.rows, told.states.count("failed")))


async def show_parts(session: AsyncSession, routine: RoutineView, run_id: UUID) -> Told:
    """What each part shows, kept with the run."""
    user_id, now = await require_user(session), clock.now()
    quiet = await quiet_line(session, routine, now)
    kept = {"run_id": run_id, "user_id": user_id, "routine_id": routine.id, "name": routine.name}
    await session.execute(insert(RoutineRun).values(**kept, lines=None if quiet is None else [quiet]))
    told = Told()
    for position, part in enumerate(each for each in routine.parts if each.is_on):
        if isinstance(part.part, OwnPart):
            shown = await _yours(session, part, answered=routine.answered)
        elif quiet is not None:
            shown = {"kind": part.part.kind, "state": "nothing", "rows": []}
        else:
            shown = {"kind": part.part.kind, **await _built_in(session, part, part.part, now, told)}
        told.states.append(shown["state"])
        ids = {"id": uuid.uuid7(), "user_id": user_id, "run_id": run_id, "part_id": part.id}
        await session.execute(insert(RoutineRunPart).values(**ids, position=position, name=part.name, **shown))
    # One you answer is read part by part: a model words those that are only read
    if "shown" in told.states and not routine.answered:
        wording = await _word(session, tainted=told.untrusted)
        await session.execute(update(RoutineRun).where(RoutineRun.run_id == run_id).values(wording_run_id=wording))
    return told


def outcome_of(told: Told) -> Outcome:
    states = told.states
    if states and set(states) == {"failed"}:
        return Outcome(result=RunResult.FAILED, output="None of its parts could be read")
    if not {"shown", "yours", "failed"} & set(states):
        return Outcome(result=RunResult.SILENT, output="Nothing to say")
    failed = states.count("failed")
    more = f". {failed} could not be read" if failed else ""
    said = len(states) - states.count("nothing") - failed
    return Outcome(result=RunResult.DELIVER, output=f"{said} parts{more}" if said != 1 else f"1 part{more}")


async def _built_in(
    session: AsyncSession, view: RoutinePartView, part: BuiltInPart, now: datetime, told: Told
) -> dict[str, Any]:
    try:
        async with session.begin_nested():
            kind = part_kind(part.kind)
            rows = await kind.rows(session, kind.settings.model_validate(part.settings), now)
            rows = [each for each in rows if not kind.only_new or told.is_new(each)]
            said = [PartRow.model_validate(each).model_dump(mode="json") for each in rows]
    except RunStoppedError:
        raise
    except Exception as error:  # noqa: BLE001 - whatever stops one part, the others go on
        get_logger().exception("A part of a routine failed", part=view.name, kind=part.kind)
        return {"state": "failed", "rows": [], "problem": type(error).__name__}
    told.rows.append((kind, rows))
    return {"state": "shown" if said else "nothing", "rows": said}


async def _yours(session: AsyncSession, view: RoutinePartView, *, answered: bool) -> dict[str, Any]:
    row = (await session.execute(select(RoutinePart).where(RoutinePart.id == view.id))).scalar_one()
    kept = {"words": row.words, "template_id": row.page_id, "new_page": row.new_page}
    shown = {"state": "yours", "rows": [], **kept}
    if answered:
        return shown  # a chat, from when you come to it (`jess.chat.routines`)
    from jess.commands.routines.part_run import run_part  # noqa: PLC0415 - it uses models, which use commands
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415
    from jess.tools.grants import grants_for  # noqa: PLC0415 - tools use the commands

    new = NewRun(RunKind.AGENT, "routine_part", grants=grants_for(RunKind.AGENT, "routine_part"))
    return shown | {"part_run_id": await queue_run(session, run_part, new)}


async def _word(session: AsyncSession, *, tainted: bool) -> UUID:
    from jess.commands.routines.word_run import word_rows  # noqa: PLC0415 - as above
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415

    # Of kind `model`: one answer, with no tools, so that rows of someone else's words can start nothing
    return await queue_run(session, word_rows, NewRun(RunKind.MODEL, "background", tainted=tainted))
