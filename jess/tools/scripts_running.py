"""
Running a script of the library (tech §4.6), in the sandbox, without network: data goes in, and data comes out.

Only the version that passed its checks runs. What each run did is a row of `runs`, whose parent is the run that asked.
"""

import asyncio
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any
from uuid import uuid7

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import func, insert, select

from jess.commands.library.changing import look_over
from jess.commands.library.installing import installed
from jess.commands.library.listing import is_for, spaces_of
from jess.commands.library.recorded import Library
from jess.commands.refused import CommandError
from jess.commands.runs.leases import RunKind
from jess.commands.runs.policy import signature
from jess.commands.runs.registry import RunResult
from jess.db.library_models import LibraryFile
from jess.db.time_models import OUTPUT_LENGTH, Run
from jess.db.user import require_user
from jess.library.bench import Bench
from jess.library.checks import command
from jess.library.tree import script_path
from jess.outside.sources import Whose, declare
from jess.tools.registry import Call, Result, tool
from jess.tools.sandboxed import ASKS_FOR_ROOM, BESIDE, Job, Ran, Worked, run_beside
from jess.tools.scripts import NoSuchScriptError
from shared.sandbox_frames import Reason

# What `programs/run.py` ends with when what it was given isn't what the script takes: the script itself didn't run
_BAD_INPUT = 65
_ANSWER_LENGTH = 100_000


class OtherSpaceError(CommandError):
    status = 403
    code = "other_space"

    def __init__(self) -> None:
        super().__init__("This script is for another space than what you are working on")


class RunWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(max_length=60)]
    # What it takes, as its schema says (scripts_read, scripts_find)
    given: dict[str, Any] = {}
    seconds: Annotated[int, Field(ge=1, le=1800)] = 120


class ScriptRan(Ran):
    # What it gives, as JSON. Null: it failed, and `errors` says why
    answer: Any = None
    # It was given something else than what it takes, so it didn't run
    bad_input: bool = False


declare(ScriptRan, Whose.ROW)


@dataclass(frozen=True)
class _Did:
    """For its row: the script as it was, when it started, and what came of it."""

    name: str
    version: str
    started: datetime
    outcome: RunResult | None
    said: str


@tool(
    "scripts_run",
    "Run a script of the library on data you give it. It starts in the folder of the task's files, and what it leaves"
    " there is kept.",
    RunWanted,
    answers=ScriptRan,
    commands=ASKS_FOR_ROOM,
)
async def run(call: Call, wanted: RunWanted) -> Result:
    bench = Bench.of(call.held)
    library = await look_over(bench)
    version = await _version(call, library, wanted.name)
    packages = await installed(bench, library.in_use)
    beside = {**packages, **library.in_use, "given.json": json.dumps(wanted.given).encode()}
    job = Job(
        command("run", wanted.name),
        seconds=wanted.seconds,
        beside={f"{BESIDE}{name}": each for name, each in beside.items()},
    )
    started = call.clock()
    try:
        done = await run_beside(call, job)
    except asyncio.CancelledError:
        # Stopped: that it ran is history all the same
        stopped = _Did(wanted.name, version, started, None, "Stopped")
        await asyncio.shield(asyncio.create_task(_record(call, stopped)))
        raise
    answer = _answer(done)
    if done.ran.exit_code != _BAD_INPUT:
        worked = done.ran.ended is Reason.FINISHED and done.ran.exit_code == 0
        said = json.dumps(answer, ensure_ascii=False) if worked else done.ran.errors or done.said
        outcome = RunResult.DELIVER if worked else RunResult.FAILED
        await _record(call, _Did(wanted.name, version, started, outcome, said))
    content = ScriptRan(**dict(done.ran), answer=answer, bad_input=done.ran.exit_code == _BAD_INPUT)
    return Result(f"{wanted.name}: {done.said}", content, done.card, done.output)


async def _version(call: Call, library: Library, name: str) -> str:
    path = script_path(name)
    async with call.transaction() as session:
        query = select(LibraryFile.space_id).where(LibraryFile.path == path)
        row = (await session.execute(query)).first()
        if row is None or path not in library.in_use or (version := library.version(path)) is None:
            raise NoSuchScriptError([name])
        spaces = await spaces_of(session, item_id=call.held.item_id, chat_id=call.held.chat_id)
        if not is_for(row.space_id, spaces):
            raise OtherSpaceError
    return version


def _answer(done: Worked) -> object:
    said = done.left.get(f"{BESIDE}answer.json", b"")[: _ANSWER_LENGTH + 1]
    if done.ran.exit_code != 0 or not said:
        return None
    if len(said) > _ANSWER_LENGTH:
        return f"[It gives more than {_ANSWER_LENGTH} characters: have it write a file instead]"
    try:
        return json.loads(said)
    except ValueError:
        return None


async def _record(call: Call, did: _Did) -> None:
    async with call.held.record.transaction() as session:
        tainted = (await session.execute(select(Run.tainted).where(Run.id == call.held.id))).scalar_one()
        failed = did.outcome is RunResult.FAILED
        said = did.said.replace("\0", "")[:OUTPUT_LENGTH]
        values = {
            "id": uuid7(),
            "user_id": await require_user(session),
            "kind": RunKind.SCRIPT,
            "trigger": "run",
            "script": did.name,
            "script_version": did.version,
            "parent_run_id": call.held.id,
            "item_id": call.held.item_id,
            "status": "stopped" if did.outcome is None else "finished",
            "result": did.outcome,
            "output": said,
            "signature": signature(said) if failed else None,
            "tainted": tainted,
            "started_at": did.started,
            "finished_at": func.now(),
        }
        await session.execute(insert(Run).values(**values))
