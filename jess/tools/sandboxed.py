"""
A program run for a tool (tech §1.6, §1.7): the task's files go with it, and what it changed in them comes back.

What it gives back is someone else's words once the run or its files hold some, or when it could reach a service: nobody
can tell then what it printed.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from uuid import UUID

from pydantic import BaseModel

from jess.commands.decisions.raising import RaiseApproval
from jess.commands.layer import CommandError
from jess.commands.proposals.workspaces import propose_room
from jess.commands.refused import AskedYouError
from jess.commands.workspaces.kept import AllFullError, FullError, Opened, PutBack, is_tainted, open_workspace, put_back
from jess.commands.workspaces.way_out import way_out
from jess.outside.sources import Whose, declare
from jess.sandbox.client import Limits, OnMessage, Program
from jess.sandbox.running import run_program
from jess.tools.loaded import Loaded, record_sources
from jess.tools.registry import Call, Result
from jess.tools.ways_out import asked_for
from shared.egress_contract import StartEgress
from shared.sandbox_frames import Reason

# What a model reads of what was printed, each way, and what Show work keeps
MOST_SHOWN = 20_000
_MOST_NAMES = 100
# Where a program finds what isn't the task's: no file of a task has such a name
BESIDE = ".library/"
_MB = 1024 * 1024
# The sandbox's own most (jess_sandbox/asked.py)
_MOST_FILES_MB = 512
# Every tool that may ask for more room
ASKS_FOR_ROOM = (RaiseApproval,)


class FullAskedError(AskedYouError):
    code = "no_room"


class Ran(BaseModel):
    # By itself, or by the limit it met: its files are then as they were before
    ended: Reason
    exit_code: int | None
    printed: str
    errors: str
    # The files it wrote, changed or deleted, a hundred names at most
    changed: list[str]
    # Left out: links, and names that lead outside the task's files
    refused: list[str]
    # More than the task's files may take, so none was kept: the user is asked for more room, but by a sub-run
    files_kept: bool = True
    untrusted: bool


declare(Ran, Whose.ROW)


@dataclass(frozen=True)
class Job:
    command: Sequence[str]
    hosts: Sequence[str] = ()
    key_id: UUID | None = None
    seconds: float = 120
    # Files that go with the task's, under `BESIDE`: they are none of them, and never come back into them
    beside: Mapping[str, bytes] = field(default_factory=dict)
    # What a script may reach, in place of `hosts`: worked out from what it declares (`ways_out.for_script`)
    reach: StartEgress | None = None
    # Without the task's files, for one that may reach a service you never allowed: what it leaves is added to them
    alone: bool = False
    # What it leaves counts only once it ended well: one that broke starts again from the files as they were
    whole: bool = False
    # Answers a script's calls of Jess's tools
    on_message: OnMessage | None = None


@dataclass(frozen=True)
class Worked:
    """What came of a program: what the model reads, and what it left under `BESIDE`."""

    ran: Ran
    left: Mapping[str, bytes]
    # The card for more room, if one was raised
    card: UUID | None

    @property
    def said(self) -> str:
        if self.ran.ended is not Reason.FINISHED:
            return f"Stopped by its limit: {self.ran.ended}"
        return "Ran" if self.ran.exit_code == 0 else f"Ran, exit code {self.ran.exit_code}"

    @property
    def output(self) -> str:
        return "\n".join(each.rstrip("\n") for each in (self.ran.printed, self.ran.errors) if each)


async def opened(call: Call, *, to_read: bool = False) -> Opened:
    """
    The run's workspace. A card asks for more room when all the workspaces together are full.

    `to_read`: an empty one when it has none yet, so there is nothing to ask.
    """
    try:
        async with call.transaction() as session:
            return await open_workspace(session, call.held, to_read=to_read)
    except AllFullError as error:
        raise await _ask_for_room(call, None, error) from error


async def keep_files(call: Call, before: Opened, files: Mapping[str, bytes], *, outside: bool = False) -> PutBack:
    """`files`: all there are now. A card asks for more room when they are too many: nothing changes meanwhile."""
    try:
        async with call.transaction() as session:
            return await put_back(session, call.held, before, files, outside=outside)
    except FullError as error:
        raise await _ask_for_room(call, error.workspace_id, error) from error


async def _ask_for_room(call: Call, workspace_id: UUID | None, error: CommandError) -> AskedYouError:
    if call.held.is_sub_run:
        return FullAskedError(f"{error}: only the run that started this one can ask the user for more", None)
    async with call.transaction() as session:
        card = await propose_room(session, workspace_id)
    said = "the user is asked for more" if card else "the user gave no more, or it is the most there can be"
    return FullAskedError(f"{error}: {said}", card.id if card else None)


async def run_job(call: Call, job: Job) -> Result:
    done = await run_beside(call, job)
    return Result(done.said, done.ran, done.card, output=done.output)


async def run_beside(call: Call, job: Job) -> Worked:
    asked = job.reach or await asked_for(call, job.hosts, job.key_id)
    before = await opened(call)
    async with way_out(call.held, asked) as out:
        if job.on_message is not None and (out.is_open or before.tainted):
            # Before its first call: nobody can tell what it writes in Jess from what it reads there
            await _taint(call)
        # Twice the room: a program may need more on its way, and one that leaves too much has you asked for more
        room = min(2 * before.room_mb + sum(map(len, job.beside.values())) // _MB, _MOST_FILES_MB)
        program = Program(
            tuple(job.command),
            files={**({} if job.alone else _apart(before.held.files, beside=False)), **job.beside},
            environment=out.environment,
            limits=Limits(seconds=job.seconds, files_mb=room),
            way_out=out.token,
        )
        ended = await run_program(program, for_chat=call.held.chat_id is not None, on_message=job.on_message)
    outside, card = out.is_open or before.tainted, None
    changed, refused, kept = list[str](), [*before.held.refused, *ended.refused], True
    if ended.reason is Reason.FINISHED and not (job.whole and ended.exit_code != 0):
        try:
            left = _apart(ended.files, beside=False)
            after = {**before.held.files, **left} if job.alone else left
            done = await keep_files(call, before, after, outside=outside)
            changed, refused = done.changed, [*refused, *done.refused]
        except FullAskedError as error:
            kept, card = False, error.decision_id
    async with call.transaction() as session:
        # Also what it read while the program ran
        outside = outside or await is_tainted(session, call.held)
    printed, errors = _text(ended.out), _text(ended.err)
    ran = Ran(
        ended=ended.reason,
        exit_code=ended.exit_code,
        printed=printed,
        errors=errors,
        changed=changed[:_MOST_NAMES],
        refused=refused[:_MOST_NAMES],
        files_kept=kept,
        untrusted=outside,
    )
    return Worked(ran, _apart(ended.files, beside=True), card)


async def _taint(call: Call) -> None:
    async with call.transaction() as session:
        await record_sources(session, call.held.id, Loaded(untrusted=True))


def _apart(files: Mapping[str, bytes], *, beside: bool) -> dict[str, bytes]:
    return {name: content for name, content in files.items() if name.startswith(BESIDE) is beside}


def _text(printed: bytes) -> str:
    """Its start and its end, when it is long."""
    said = printed.decode("utf-8", "replace").replace("\0", "")
    left = len(said) - MOST_SHOWN
    half = MOST_SHOWN // 2
    return said if left <= 0 else f"{said[:half]}\n[{left} characters left out]\n{said[-half:]}"
