"""
A script of the library, as a part of a routine (tech §3.13): run with its settings, and no model is called.

What it gives is kept typed, for the parts after it. The words of others in it are marked when a model reads them, not
here. One that asks you something ends its run, and goes on with your answer. One that breaks is mended, and goes on.
"""

import json
from typing import Any

from sqlalchemy import select, update

from jess.commands.routines.found import as_given, found_before
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.parking import Parked
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.library_models import LibraryFile
from jess.db.plain import plain
from jess.db.routine_models import RoutineRunPart
from jess.library.tree import script_path
from jess.tools.loaded import Loaded, record_sources
from jess.tools.registry import TOOLS, Call, Result
from jess.tools.scripts_mending import LeftOutError, ScriptStuckError
from jess.tools.scripts_running import RunWanted, ScriptRan

_GIVEN, _WHERE = "given", "script"


async def run_script(held: HeldRun, shown: RoutineRunPart) -> Outcome | Parked:
    assert shown.script is not None  # noqa: S101 - whoever calls looked
    before = held.state
    given: dict[str, Any] = before[_GIVEN] if before else await _given(held, shown, shown.script)
    tool = TOOLS["scripts_run"]
    goes_on = None if before is None else {**before[_WHERE], "answer": before["answer"]}
    try:
        ran = await tool.function(Call(held, tool.commands, goes_on=goes_on), RunWanted(name=shown.script, given=given))
    except ScriptStuckError:
        # The tool's own words are for a model, and you read these
        return Outcome(result=RunResult.FAILED, output="It broke, and I couldn't mend it. A card asks you what to do")
    except LeftOutError:
        return Outcome(result=RunResult.SILENT, output="Left out, as you said")
    if ran.stopped is not None:
        return Parked(ran.stopped.title, {_GIVEN: given, _WHERE: ran.stopped.state})
    return await _kept(held, shown, ran)


async def _given(held: HeldRun, shown: RoutineRunPart, script: str) -> dict[str, Any]:
    async with held.record.transaction() as session:
        takes = select(LibraryFile.takes).where(LibraryFile.path == script_path(script))
        found = await found_before(session, shown.run_id, shown.position)
        return as_given(found, (await session.execute(takes)).scalar_one_or_none()) | (shown.settings or {})


async def _kept(held: HeldRun, shown: RoutineRunPart, ran: Result) -> Outcome:
    done = ran.content
    assert isinstance(done, ScriptRan)  # noqa: S101 - what the tool answers
    gave = plain(done.answer)
    async with held.record.transaction() as session:
        if done.untrusted:
            await record_sources(session, held.id, Loaded(untrusted=True))
        await session.execute(update(RoutineRunPart).where(RoutineRunPart.id == shown.id).values(gave=gave))
    if done.exit_code != 0 or gave is None:
        why = done.errors.strip().splitlines()[-1:] or [ran.said]
        return Outcome(result=RunResult.FAILED, output=f"The script failed: {why[0]}")
    said = _said(gave)
    return Outcome(result=RunResult.DELIVER if said else RunResult.SILENT, output=said or "Nothing to say")


def _said(gave: object) -> str:
    """What you read of it: each thing it gave, by its name. Empty when all it gave is."""
    if not isinstance(gave, dict):
        return _value(gave)
    fields = {str(name).replace("_", " ").capitalize(): _value(each) for name, each in gave.items()}
    lines = {name: each for name, each in fields.items() if each}
    return next(iter(lines.values())) if len(fields) == 1 and lines else _listed(lines)


def _listed(lines: dict[str, str]) -> str:
    return "\n".join(f"- {name}: {each}" for name, each in lines.items())


def _value(value: object) -> str:
    if value is None or value in ("", [], {}):
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(isinstance(each, str) for each in value):
        return ", ".join(value)
    return json.dumps(value, ensure_ascii=False)
