"""
A routine made of parts, for the time engine (tech §3.13): when it is next, and the script of its run.

The script asks each part in turn, and keeps what each showed with the run. A built-in part gives its rows, or nothing;
one that fails says so, and the others go on. Then, in the same transaction, it queues what takes a run of its own: the
first of your own parts, scripts and skills, which the others follow (`chaining`), and one that words the rows. In a
routine you answer, your own parts and the skills are chats. Whatever comes of those, the rows are there.

Those Jess ships say what they found as their run's output, for their notification (`result`), and wait for the new
times of what slipped. On a day with nothing to tell, the wrap is one line. The weekly review has a script of its own.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from typing import Any
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.planning.end_of_day import is_looking
from jess.commands.routines.chaining import start_next
from jess.commands.routines.first_run import show_first_run
from jess.commands.routines.hours import next_run, your_hours
from jess.commands.routines.kinds import PART_KINDS, Moment, PartKind, PartRow, part_kind
from jess.commands.routines.result import result_line
from jess.commands.routines.rows import PREFIX, list_routines
from jess.commands.routines.schedule import WhenHappens
from jess.commands.routines.shipped import late_limit, own_script, quiet_line, title_of
from jess.commands.routines.spec import (
    BuiltInPart,
    OwnPart,
    PartSpec,
    RoutinePartView,
    RoutineView,
    ScriptPart,
    SkillPart,
)
from jess.commands.routines.watching import take_events
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.runs.registry import Kept, Outcome, Routine, RunResult, register_kept
from jess.commands.series import clock
from jess.db.fencing import RunStoppedError, fence_of
from jess.db.routine_models import RoutinePart, RoutineRun, RoutineRunPart
from jess.db.user import require_user
from shared.core.logging import get_logger

# A part that says what it says in a run of its own: shown or failed, it is no news of the routine
_APART = "apart"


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
            calls_model=_calls_model(each),
            late_limit=late_limit(each.shipped),
            check_in=title_of(each),
            tells_output=_tells(each),
            holds_back=is_looking if _tells(each) else None,
            empty=each.empty,
            lacks=tuple(part.name for part in each.parts if part.is_on and part.part_gone),
            after_try=show_first_run if each.asked else None,
        )
        for each in routines
    }


def _calls_model(routine: RoutineView) -> bool:
    """One you answer is read part by part: no model words it. A script calls none either."""
    return not routine.answered and any(each.is_on and not isinstance(each.part, ScriptPart) for each in routine.parts)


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
    events = tuple(await take_events(session, routine, run_id, now))
    starts_on = routine.schedule.event if isinstance(routine.schedule, WhenHappens) else None
    moment = Moment(now, await _since(session, routine, run_id), events, starts_on)
    told = Told()
    for position, part in enumerate(each for each in routine.parts if each.is_on):
        if not isinstance(part.part, BuiltInPart):
            shown = await _with_a_run(session, part, part.part, answered=routine.answered)
        elif quiet is not None:
            shown = {"kind": part.part.kind, "state": "nothing", "rows": []}
        else:
            shown = {"kind": part.part.kind, **await _built_in(session, part, part.part, moment, told)}
        told.states.append(_APART if _is_apart(part.part) and shown["state"] != "nothing" else shown["state"])
        ids = {"id": uuid.uuid7(), "user_id": user_id, "run_id": run_id, "part_id": part.id}
        await session.execute(insert(RoutineRunPart).values(**ids, position=position, name=part.name, **shown))
    await start_next(session, run_id)
    # One you answer is read part by part: a model words those that are only read
    if "shown" in told.states and not routine.answered:
        wording = await _word(session, tainted=told.untrusted)
        await session.execute(update(RoutineRun).where(RoutineRun.run_id == run_id).values(wording_run_id=wording))
    return told


async def _since(session: AsyncSession, routine: RoutineView, run_id: UUID) -> datetime | None:
    """When it ran before. None: never."""
    query = select(func.max(RoutineRun.created_at)).where(
        RoutineRun.routine_id == routine.id, RoutineRun.run_id != run_id
    )
    return (await session.execute(query)).scalar_one()


def outcome_of(told: Told) -> Outcome:
    states = told.states
    if states and set(states) == {"failed"}:
        return Outcome(result=RunResult.FAILED, output="None of its parts could be read")
    if not {"shown", "yours", "next", "failed"} & set(states):
        return Outcome(result=RunResult.SILENT, output="Nothing to say")
    failed = states.count("failed")
    more = f". {failed} could not be read" if failed else ""
    said = len(states) - states.count("nothing") - states.count(_APART) - failed
    return Outcome(result=RunResult.DELIVER, output=f"{said} parts{more}" if said != 1 else f"1 part{more}")


async def _built_in(
    session: AsyncSession, view: RoutinePartView, part: BuiltInPart, moment: Moment, told: Told
) -> dict[str, Any]:
    try:
        async with session.begin_nested():
            kind = part_kind(part.kind)
            settings = kind.settings.model_validate(part.settings)
            if kind.of_run is not None:
                rows = await kind.of_run(session, settings, moment)
            else:
                rows = await kind.rows(session, settings, moment.now)
            rows = [each for each in rows if not kind.only_new or told.is_new(each)]
            said = [PartRow.model_validate(each).model_dump(mode="json") for each in rows]
    except RunStoppedError:
        raise
    except Exception as error:  # noqa: BLE001 - whatever stops one part, the others go on
        get_logger().exception("A part of a routine failed", part=view.name, kind=part.kind)
        return {"state": "failed", "rows": [], "problem": type(error).__name__}
    if said and kind.worded_by is not None:
        worded = await kind.worded_by(session, any(each.untrusted for each in rows))
        return {"state": "shown", "rows": said, "part_run_id": worded}
    told.rows.append((kind, rows))
    return {"state": "shown" if said else "nothing", "rows": said}


def _is_apart(part: PartSpec) -> bool:
    kind = PART_KINDS.get(part.kind) if isinstance(part, BuiltInPart) else None
    return kind is not None and kind.worded_by is not None


async def _with_a_run(
    session: AsyncSession, view: RoutinePartView, part: OwnPart | ScriptPart | SkillPart, *, answered: bool
) -> dict[str, Any]:
    """`next`: its run starts once those before it ended. `yours`: a chat, from when you come to it (`jess.chat.routines`)."""
    if isinstance(part, ScriptPart):
        return {"state": "next", "rows": [], "script": part.script, "settings": part.settings}
    shown = {"state": "yours" if answered else "next", "rows": []}
    if isinstance(part, SkillPart):
        return shown | {"skill": part.skill, "settings": part.settings}
    row = (await session.execute(select(RoutinePart).where(RoutinePart.id == view.id))).scalar_one()
    return shown | {"words": row.words, "template_id": row.page_id, "new_page": row.new_page}


async def _word(session: AsyncSession, *, tainted: bool) -> UUID:
    from jess.commands.routines.word_run import word_rows  # noqa: PLC0415 - as above
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415

    # Of kind `model`: one answer, with no tools, so that rows of someone else's words can start nothing
    return await queue_run(session, word_rows, NewRun(RunKind.MODEL, "background", tainted=tainted))
