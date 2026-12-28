"""
A program run for a tool (tech §1.6, §1.7): the task's files go with it, and what it changed in them comes back.

What it gives back is someone else's words once the run or its files hold some, or when it could reach a service: nobody
can tell then what it printed.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from http import HTTPStatus
from uuid import UUID

from pydantic import BaseModel

from jess.commands.decisions.raising import RaiseApproval
from jess.commands.layer import CommandError
from jess.commands.proposals.workspaces import propose_room
from jess.commands.refused import AskedYouError
from jess.commands.workspaces.kept import AllFullError, FullError, Opened, PutBack, is_tainted, open_workspace, put_back
from jess.outside.sources import Whose, declare
from jess.sandbox.client import Ended, Limits, Program, RunRefusedError, Sandbox, SandboxUnavailableError
from jess.sandbox.way_out import way_out
from jess.settings import get_settings
from jess.tools.registry import Call, Result
from jess.tools.ways_out import asked_for
from shared.sandbox_frames import Reason

# What a model reads of what was printed, each way, and what Show work keeps
MOST_SHOWN = 20_000
_MOST_NAMES = 100
# Every tool that may ask for more room
ASKS_FOR_ROOM = (RaiseApproval,)


class NoSandboxError(CommandError):
    status = HTTPStatus.SERVICE_UNAVAILABLE
    code = "no_sandbox"

    def __init__(self, why: str) -> None:
        super().__init__(f"No program can be run now: {why}")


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
    asked = await asked_for(call, job.hosts, job.key_id)
    before = await opened(call)
    async with way_out(call.held, asked) as out:
        # Twice the room: a program may need more on its way, and one that leaves too much has you asked for more
        program = Program(
            tuple(job.command),
            files=before.held.files,
            environment=out.environment,
            limits=Limits(seconds=job.seconds, files_mb=2 * before.room_mb),
            way_out=out.token,
        )
        ended = await _ended(call, program)
    outside, card = out.is_open or before.tainted, None
    changed, refused, kept = list[str](), [*before.held.refused, *ended.refused], True
    if ended.reason is Reason.FINISHED:
        try:
            done = await keep_files(call, before, ended.files, outside=outside)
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
    return Result(_said(ended), ran, card, "\n".join(each.rstrip("\n") for each in (printed, errors) if each))


async def _ended(call: Call, program: Program) -> Ended:
    try:
        return await Sandbox(get_settings().sandbox).run(program, for_chat=call.held.chat_id is not None)
    except (SandboxUnavailableError, RunRefusedError) as error:
        raise NoSandboxError(str(error)) from error


def _said(ended: Ended) -> str:
    if ended.reason is not Reason.FINISHED:
        return f"Stopped by its limit: {ended.reason}"
    return "Ran" if ended.exit_code == 0 else f"Ran, exit code {ended.exit_code}"


def _text(printed: bytes) -> str:
    """Its start and its end, when it is long."""
    said = printed.decode("utf-8", "replace").replace("\0", "")
    left = len(said) - MOST_SHOWN
    half = MOST_SHOWN // 2
    return said if left <= 0 else f"{said[:half]}\n[{left} characters left out]\n{said[-half:]}"
