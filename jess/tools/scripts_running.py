"""
Running a script of the library (tech §4.6), in the sandbox: data goes in, and data comes out.

It has the tools it declares, whose calls Jess answers (`script_calls`), and reaches the hosts it declares (`ways_out`).
One that waits for you to allow a host isn't in use. One that asks you something ends, and goes on with your answer.

Only the version that passed its checks runs. What each run did is a row of `runs`, whose parent is the run that asked.
"""

import asyncio
import json
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Annotated, Any, override
from uuid import UUID, uuid7

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import func, insert, select

from jess.commands.library.changing import look_over
from jess.commands.library.installing import installed
from jess.commands.library.listing import is_for, spaces_of
from jess.commands.library.recorded import Library
from jess.commands.library.services import ask_for_hosts, waiting_for
from jess.commands.refused import AskedYouError, CommandError
from jess.commands.runs.leases import RunKind
from jess.commands.runs.policy import signature
from jess.commands.runs.registry import RunResult
from jess.db.library_models import LibraryFile
from jess.db.time_models import OUTPUT_LENGTH, Run
from jess.db.user import require_user
from jess.library.bench import Bench
from jess.library.checks import command
from jess.library.graph import texts_in
from jess.library.needing import Needs, all_needs, stands_on
from jess.library.tree import script_path
from jess.outside.sources import Whose, declare
from jess.tools.registry import TOOLS, Call, Nothing, Result, tool
from jess.tools.sandboxed import ASKS_FOR_ROOM, BESIDE, Job, Ran, Worked, run_beside
from jess.tools.script_calls import AskedYou, ScriptCalls, with_answer
from jess.tools.scripts import NoSuchScriptError
from jess.tools.ways_out import for_script
from shared.sandbox_frames import Reason

# What `programs/run.py` ends with when what it was given isn't what the script takes: the script itself didn't run
_BAD_INPUT = 65
_ANSWER_LENGTH = 100_000


class OtherSpaceError(CommandError):
    status = 403
    code = "other_space"

    def __init__(self) -> None:
        super().__init__("This script is for another space than what you are working on")


class OneAtATimeError(CommandError):
    code = "one_at_a_time"

    def __init__(self) -> None:
        super().__init__("Another script waits for the user's answer, so this one didn't start: run it after that")


class WaitsForHostError(AskedYouError):
    """It isn't in use until you allow each service it names (D167)."""

    code = "waits_for_host"

    def __init__(self, hosts: Sequence[str], decision_id: UUID | None) -> None:
        asked = "a card asks them" if decision_id else "they said no, or only the run that started this one can ask"
        super().__init__(
            f"The user hasn't allowed scripts to reach {', '.join(hosts)}, so it isn't in use: {asked}", decision_id
        )
        self.hosts = list(hosts)

    @override
    def details(self) -> dict[str, Any]:
        return {"hosts": self.hosts}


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
    " there is kept. One that uses your tools does so as you would: what asks the user still asks.",
    RunWanted,
    answers=ScriptRan,
    commands=ASKS_FOR_ROOM,
)
async def run(call: Call, wanted: RunWanted) -> Result:
    if (before := call.goes_on) is None:
        return await _run(call, wanted)
    # Whatever comes of it now, it no longer waits
    call.held.asked = False
    try:
        return await _run(call, wanted)
    except CommandError as error:
        # It had started before the question: that it ended here is history
        started = datetime.fromisoformat(before["started"])
        await _record(call, _Did(wanted.name, before["version"], started, RunResult.FAILED, str(error)))
        raise


async def _run(call: Call, wanted: RunWanted) -> Result:
    bench = Bench.of(call.held)
    library = await look_over(bench)
    version = await _version(call, library, wanted.name)
    needs = all_needs(script_path(wanted.name), library.in_use)
    await _refuse_waiting(call, library, wanted.name)
    beside = {
        **await installed(bench, library.in_use),
        **library.in_use,
        "given.json": json.dumps(wanted.given).encode(),
    }
    before = call.goes_on or {}
    calls = ScriptCalls(
        call,
        frozenset(needs.tools),
        _written(library, wanted.name),
        reaches=bool(needs.hosts),
        journal=with_answer(before) if before else [],
    )
    job = Job(
        command("run", wanted.name),
        seconds=wanted.seconds,
        beside={f"{BESIDE}{name}": each for name, each in beside.items()},
        reach=await for_script(call, needs),
        alone=bool(needs.hosts) and not needs.tools,
        on_message=calls,
    )
    started = datetime.fromisoformat(before["started"]) if before else call.clock()
    did = _Did(wanted.name, version, started, None, "Stopped")
    async with _one_that_asks(call, needs):
        try:
            done = await run_beside(call, job)
        except AskedYou as asked:
            call.held.asked = True
            state = {**asked.stopped.state, "started": started.isoformat(), "version": version}
            stopped = replace(asked.stopped, state=state)
            return Result(f"Asked: {stopped.title}", Nothing(), stopped.decision_id, stopped=stopped)
        except asyncio.CancelledError:
            # Stopped: that it ran is history all the same
            await asyncio.shield(asyncio.create_task(_record(call, did)))
            raise
    return await _ended(call, did, done)


async def _ended(call: Call, did: _Did, done: Worked) -> Result:
    answer = _answer(done)
    # One that goes on had run, whatever it takes now
    if call.goes_on is not None or done.ran.exit_code != _BAD_INPUT:
        worked = done.ran.ended is Reason.FINISHED and done.ran.exit_code == 0
        said = json.dumps(answer, ensure_ascii=False) if worked else done.ran.errors or done.said
        await _record(call, replace(did, outcome=RunResult.DELIVER if worked else RunResult.FAILED, said=said))
    content = ScriptRan(**dict(done.ran), answer=answer, bad_input=done.ran.exit_code == _BAD_INPUT)
    return Result(f"{did.name}: {done.said}", content, done.card, done.output)


@asynccontextmanager
async def _one_that_asks(call: Call, needs: Needs) -> AsyncIterator[None]:
    """Those that may ask you something take turns, and none starts while another waits for your answer."""
    if not any(name in TOOLS and TOOLS[name].waits for name in needs.tools):
        yield
        return
    async with call.held.asking:
        if call.held.asked:
            raise OneAtATimeError
        yield


async def _refuse_waiting(call: Call, library: Library, name: str) -> None:
    async with call.transaction() as session:
        if not (hosts := await waiting_for(session, library.in_use, name)):
            return
        cards = [] if call.held.is_sub_run else await ask_for_hosts(session, library.in_use, [name])
    raise WaitsForHostError(hosts, cards[0].id if cards else None)


def _written(library: Library, name: str) -> frozenset[str]:
    paths = stands_on(script_path(name), library.in_use)
    return frozenset[str]().union(*(texts_in(library.in_use[path]) for path in paths))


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
