"""
The run that reads an app for an import (tech §1.3, §4.8): it has the script written when there is none, and runs it.

Tainted from its start, as the app's words may be anyone's. No model is asked anything in it, and it has no tool but
those of its script (`jess.tools.import_apps`), which only read that one app and keep what it gives on Jess's disk.
"""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.from_apps.kept import Fetched, Index, MadeFile
from jess.commands.from_apps.moving import cant_read, reading_of
from jess.commands.from_apps.reading import reads_of
from jess.commands.from_apps.running import RanOnce, run_once, wrong_needs
from jess.commands.from_apps.shapes import Shape, merged
from jess.commands.from_apps.telling import counts_of, told_once_read, unread_of
from jess.commands.from_apps.writing import Source, sampled, write_script
from jess.commands.importing import in_chat
from jess.commands.importing.failing import failed_with
from jess.commands.imports.folder import Dumps
from jess.commands.imports.reading import queue_reading
from jess.commands.imports.views import ImportState
from jess.commands.library.changing import look_over
from jess.commands.library.recorded import Library
from jess.commands.library.writing_alone import Failed, Script
from jess.commands.mcp.using import Usable
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.sources.queueing import CantReadError, Failure
from jess.db.fencing import RunStoppedError, check_fence
from jess.db.import_app_models import ImportApp
from jess.db.import_models import ImportFile, ImportRow
from jess.db.mcp_models import McpServerRow
from jess.db.pause import JessIsUpdatingError
from jess.library.bench import Bench
from jess.library.tree import script_path, test_of

# Scripts written in one run: the first, and those that mend it
_MOST_WRITTEN = 3
# Tries that brought nothing, after which what the app fails to give is the script's fault
_PATIENT = 4
_GONE = Failure("app_gone", "This app isn't connected any more, or has no tool that reads", again=False)
_NO_SCRIPT = Failure("no_script", "I couldn't write a script that reads this app", again=False)


class _TroubleError(CantReadError):
    """`seconds`: when to go on, as the app says. `went_on`: more was read before it."""

    def __init__(self, failure: Failure, seconds: int | None, *, went_on: bool) -> None:
        super().__init__(failure)
        self.seconds, self.went_on = seconds, went_on


@dataclass
class _Reading:
    held: HeldRun
    source: Source
    fetched: Fetched
    reads: Mapping[str, Usable]
    library: Library
    # A script for another part of the same app
    like: str | None
    # Tries before this one that brought nothing
    tries: int
    shapes: dict[str, Shape] | None = None
    written: int = 0

    async def write(self, fault: str | None) -> None:
        """The first time, or again with what is wrong with the one there is."""
        if self.written == _MOST_WRITTEN:
            raise CantReadError(_NO_SCRIPT)
        self.written += 1
        if self.shapes is None:
            self.shapes = await sampled(self.held, self.reads)
        name, failed = self.source.script, None
        if fault is not None and (code := self.library.in_use.get(script_path(name))) is not None:
            tests = self.library.in_use.get(test_of(script_path(name)), b"")
            failed = Failed(Script(code=code.decode(), tests=tests.decode()), fault)
        made = await write_script(self.held, self.library, self.source, self.reads, self.shapes, failed, self.like)
        if made is None:
            raise CantReadError(_NO_SCRIPT)
        self.library = made

    def learn(self, ran: RanOnce) -> None:
        for tool, shape in ran.shapes.items():
            known = (self.shapes or {}).get(tool)
            self.shapes = {**(self.shapes or {}), tool: shape if known is None else merged([known, shape])}


@agent_job(name="imports.fetch_run")
async def read_from_app(held_run: HeldRun) -> Outcome:
    seconds, went_on = None, False
    try:
        return await _read(held_run)
    except RunStoppedError, JessIsUpdatingError:
        raise
    except _TroubleError as error:
        failure, seconds, went_on = error.failure, error.seconds, error.went_on
    except CantReadError as error:
        failure = error.failure
    except Exception as error:  # noqa: BLE001 - whatever stops it, the import says so and is tried again
        failure = failed_with(error, held_run.id)
    async with held_run.record.transaction() as session:
        if (app := await reading_of(session, held_run.id)) is not None:
            await cant_read(session, app, failure, seconds=seconds, went_on=went_on)
            await in_chat.end(session, held_run.id)
    return Outcome(result=RunResult.FAILED, output=failure.why)


async def _read(held: HeldRun) -> Outcome:
    async with held.record.transaction() as session:
        if (app := await reading_of(session, held.id)) is None:
            return Outcome(result=RunResult.SILENT, output="It isn't to be read any more")
        import_id, server_id, tries = app.import_id, app.server_id, app.tries
        server = None if server_id is None else await session.get(McpServerRow, server_id)
        if server is None:
            raise CantReadError(_GONE)
        source = Source(server.id, server.name, server.space_id, app.bring)
        before = select(ImportApp.bring).where(ImportApp.server_id == server.id).order_by(ImportApp.import_id.desc())
        others = [
            Source(server.id, server.name, server.space_id, each).script for each in await session.scalars(before)
        ]
    if not (reads := await reads_of(held.record, source.server_id)):
        raise CantReadError(_GONE)
    library = await look_over(Bench.of(held))
    there = [each for each in others if each != source.script and script_path(each) in library.in_use]
    fetched = Fetched(Dumps.configured().of(import_id))
    reading = _Reading(held, source, fetched, reads, library, next(iter(there), None), tries)
    index = await _all_of_it(reading)
    made = await asyncio.to_thread(fetched.make_dump)
    async with held.record.transaction() as session:
        await _hand_on(session, held, index, made)
    await asyncio.to_thread(fetched.delete)
    return Outcome(result=RunResult.DELIVER, output=f"Read {len(index.kept)} things")


async def _all_of_it(reading: _Reading) -> Index:
    """Run it until it says that it is at the end, mending the script when it is wrong."""
    name, mended = reading.source.script, False
    if script_path(name) not in reading.library.in_use or wrong_needs(name, reading.library.in_use):
        await reading.write(None)
    while True:
        patient = reading.tries < _PATIENT
        ran = await run_once(reading.held, reading.library, name, reading.fetched, patient=patient)
        reading.learn(ran)
        if (trouble := ran.trouble) is not None:
            failure = Failure(trouble["error"], str(trouble["detail"]), again=trouble["error"] != "too_much_there")
            raise _TroubleError(failure, trouble.get("seconds"), went_on=ran.went_on)
        if ran.fault is not None:
            await reading.write(ran.fault)
            continue
        index = await asyncio.to_thread(reading.fetched.index)
        # Once, for one just written: a count that never fits is the app's way of counting, and is said
        if (short := _short(index)) is None or mended or not reading.written:
            return index
        mended = True
        try:
            await reading.write(short)
        except CantReadError as error:
            if error.failure is not _NO_SCRIPT or not index.kept:
                raise
            # It can't be mended, and what it read is there: the difference is said
            return index


def _short(index: Index) -> str | None:
    """What the script seems to have passed over, by numbers alone."""
    if not index.kept:
        return "It ended well, and kept nothing"
    missing = [each for each in counts_of(index) if (each["said"] or 0) > each["came"] + each["unread"]]
    if not missing:
        return None
    said = [f"of {each['said']} {each['kind']}, it kept {each['came']}" for each in missing]
    return f"It ended before it had all that the app says there is: {', '.join(said)}"


async def _hand_on(session: AsyncSession, held: HeldRun, index: Index, made: list[MadeFile]) -> None:
    """What was read is a dump like one you added, from here on."""
    await check_fence(session)
    if (app := await reading_of(session, held.id)) is None:
        raise RunStoppedError
    chat_id = await in_chat.hold(session, app.import_id)
    row = await session.get_one(ImportRow, app.import_id, with_for_update=True, populate_existing=True)
    if row.state != ImportState.FETCHING or row.delete_asked:
        raise RunStoppedError
    shared = {"import_id": row.id, "user_id": row.user_id}
    files = [
        shared
        | {"number": each.number, "name": each.name, "size_bytes": each.size_bytes, "external_id": each.external_id}
        for each in made
    ]
    if files:
        await session.execute(insert(ImportFile), files)
    await session.execute(update(ImportRow).where(ImportRow.id == row.id).values(state=ImportState.READING))
    counts, unread = counts_of(index), unread_of(index)
    kept = {"run_id": None, "stuck": None, "stuck_why": None, "next_try_at": None, "counts": counts, "unread": unread}
    await session.execute(update(ImportApp).where(ImportApp.import_id == row.id).values(**kept))
    await queue_reading(session, row.id)
    await in_chat.end(session, held.id)
    if chat_id is not None:
        await in_chat.say(session, chat_id, held.id, told_once_read(row.source, counts, unread))
