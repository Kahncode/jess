"""
A script a run started that broke (tech §4.6, D171): the call waits, the script is mended, and its work goes on.

It starts again from the beginning, with the journal of what it had done: each call it made gets the answer it had,
without being made, so nothing is done twice. Its files are as they were before. One that may have reached a service
isn't started again by itself, as nobody can tell what it sent there. When the tries are over, that journal is kept, and
the same work goes on from it when it is tried again.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select

from jess.ai.failures import ModelCallError
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.layer import Actor, record_entry
from jess.commands.library.decided import is_locked
from jess.commands.library.recorded import Library
from jess.commands.refused import AskedYouError, CommandError
from jess.commands.repairs.cards import raise_stuck
from jess.commands.repairs.kept import Held, Work, begin, end, held_back, left_off, note_journal
from jess.commands.repairs.mending import Mended, mend
from jess.commands.repairs.trouble import Trouble, trouble_of
from jess.commands.runs.apart import run_apart
from jess.commands.runs.leases import finish
from jess.commands.runs.parking import carry_sources
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.runs.routines import label
from jess.db.fencing import check_fence
from jess.db.routine_models import RoutineRunPart
from jess.db.time_models import Run
from jess.library.crashes import Broke, Crash, crash_of
from jess.library.described import description_of
from jess.library.tree import script_path
from jess.sandbox.running import NoSandboxError
from jess.tools.loaded import Loaded, record_sources
from jess.tools.registry import Call, Result
from jess.tools.script_calls import WentAnotherWayError

# What the tool that runs scripts may do for it
ASKS = (RaiseDecision,)
_MOST_ANSWERS = 10
_AGAIN = (
    "It broke, and it is mended now. It may have sent something to a service before it broke, so it wasn't run again."
    " Run it again only if that does no harm twice"
)
# Its fix is in use, so the new test has nothing to fail the same way as
_ANOTHER_WAY = Crash(
    "Mended, it called Jess otherwise than it had before it broke, so it was stopped: what it did would be done twice."
    " Up to where it broke, it must make the same calls, with the same arguments"
)


class ScriptStuckError(AskedYouError):
    code = "script_stuck"

    def __init__(self, decision_id: UUID | None) -> None:
        asked = "The user decides, on a card" if decision_id else "Say so in your answer"
        super().__init__(
            f"This script breaks on what it was given, and 3 tries didn't mend it. {asked}. Go on without this one, and"
            " don't do its work another way",
            decision_id,
        )


class LeftOutError(CommandError):
    code = "left_out"

    def __init__(self) -> None:
        super().__init__("The user said to leave this one out: go on without it")


class NotFromThereError(CommandError):
    """What it had done is forgotten, so that a script that was changed isn't stopped for good."""

    code = "went_another_way"

    def __init__(self) -> None:
        super().__init__(
            "This script broke on this before, and no longer does the same up to there, so it was stopped: nothing was"
            " done twice. Run again, it starts from the beginning, and does again what it had done: only if that does"
            " no harm twice"
        )


@dataclass(frozen=True)
class Tried:
    """One run of the script: what the tool answers, and when it broke, what is known of it."""

    result: Result
    library: Library
    version: str
    broke: Broke | None = None
    # Each call it made, with its answer
    journal: tuple[dict[str, Any], ...] = ()
    # It went to its end
    worked: bool = False


# The script again, with the journal of what it did
type RunAgain = Callable[[tuple[dict[str, Any], ...]], Awaitable[Tried]]


async def where_it_was(call: Call, work: Work) -> list[dict[str, Any]] | None:
    """
    What the script had done of the same work when its tries were over; None: it is new work. Refused while its card holds the work back.

    Its answers come from what that run had read, so this one has read it too, before the script starts.
    """
    async with call.transaction() as session:
        held: Held | None = await held_back(session, work)
        before = None if held else await left_off(session, work, call.held.about_chat_id)
        if before is not None:
            await carry_sources(session, before.run_id, call.held.id)
            tainted = (await session.execute(select(Run.tainted).where(Run.id == before.run_id))).scalar_one()
            await record_sources(session, call.held.id, Loaded(untrusted=tainted))
    if held is not None:
        raise LeftOutError if held.why == "left_out" else ScriptStuckError(held.decision_id)
    return before.journal if before else None


async def note_done(call: Call, work: Work, tried: Tried) -> None:
    """Of work that went on from where it was: how far it is now."""
    async with call.held.record.transaction() as session:
        await note_journal(session, work, None if tried.worked else tried.journal)


async def not_from_there(call: Call, work: Work) -> NotFromThereError:
    async with call.held.record.transaction() as session:
        await note_journal(session, work, None)
    return NotFromThereError()


@dataclass
class _Repair:
    call: Call
    given: dict[str, Any]
    script: str
    run_again: RunAgain
    last: Tried
    # It is mended, but wasn't run again: it may have reached a service before it broke
    left_there: bool = False

    def trouble(self) -> Trouble | None:
        """None: it didn't break, or not by a mistake of its own."""
        tried = self.last
        if tried.broke is None or (crash := crash_of(tried.broke, self.script, tried.library.in_use)) is None:
            return None
        return trouble_of(self.script, crash, self.data, tried.library)

    @property
    def data(self) -> dict[str, object]:
        """What it was given, and what its last calls answered."""
        answers = [each["answer"].get("content") for each in self.last.journal[-_MOST_ANSWERS:]]
        numbered: dict[str, object] = {f"answer {number}": each for number, each in enumerate(answers, start=1)}
        return {"given": self.given, **numbered}

    async def again(self, _: Library) -> Trouble | None:
        before = self.last
        if before.broke is not None and before.broke.reached:
            self.left_there = True
            return None
        try:
            self.last = await self.run_again(before.journal)
        except WentAnotherWayError:
            return trouble_of(self.script, _ANOTHER_WAY, self.data, before.library)
        return self.trouble()


async def mended(call: Call, given: dict[str, Any], script: str, first: Tried, run_again: RunAgain) -> Result:
    """What the tool answers in the end. When nothing could be tried, or you locked it, what the script itself said, as it broke."""
    repair = _Repair(call, given, script, run_again, first)
    if (trouble := repair.trouble()) is None:
        return first.result
    work = Work(script, first.version, given)
    async with call.held.record.transaction() as session:
        if await is_locked(session, script):
            return first.result
        repair_id = await begin(session, work, call.held.id, routine=call.held.routine)
        await record_entry(session, actor=Actor.JESS, summary=f"The script {script} broke. I'm fixing it")
    try:
        done = await _in_its_run(repair, repair_id, trouble)
    except ModelCallError, NoSandboxError:
        await _ended(call, repair_id)
        return first.result
    except BaseException:
        await _ended(call, repair_id)
        raise
    version = done.library.version(script_path(script)) or first.version
    if done.works:
        async with call.held.record.transaction() as session:
            await end(session, repair_id, "mended", tries=done.tries, version=version)
        last = repair.last
        return replace(last.result, content=_not_again(last.result.content)) if repair.left_there else last.result
    raise ScriptStuckError(await _ask(repair, repair_id, done, version))


def _not_again(ran: BaseModel) -> BaseModel:
    return ran.model_copy(update={"errors": _AGAIN})


async def _in_its_run(repair: _Repair, repair_id: UUID, trouble: Trouble) -> Mended:
    async with run_apart(repair.call.held) as held:
        done = await mend(held, repair_id, repair.last.library, trouble, repair.again)
        said = f"Mended {repair.script}, try {done.tries}" if done.works else f"Didn't mend {repair.script} in 3 tries"
        await finish(held, Outcome(result=RunResult.PROGRESS if done.works else RunResult.FAILED, output=said))
        return done


async def _ended(call: Call, repair_id: UUID) -> None:
    async with call.held.record.transaction() as session:
        await end(session, repair_id, "ended")


async def _ask(repair: _Repair, repair_id: UUID, done: Mended, version: str) -> UUID | None:
    held, does = repair.call.held, description_of(done.library.in_use[script_path(repair.script)])
    if held.is_sub_run:
        # Only the run that started it may ask
        await _ended(repair.call, repair_id)
        return None
    async with repair.call.transaction() as session:
        await check_fence(session)
        # A part you answer is a chat: it goes on there
        mine = select(RoutineRunPart.id).where(RoutineRunPart.part_run_id == held.id)
        part_id = (await session.execute(mine)).scalar_one_or_none()
        if part_id is not None and held.routine is not None:
            of, name = "routine", held.routine
            title = f"I can't do one part of {await label(session, held.routine, capital=False)}"
        elif held.about_chat_id is not None:
            of, name, title = "chat", str(held.about_chat_id), "I can't do one part of what you asked"
        else:
            of, name, title = "work", str(held.id), "I can't do one part of my work"
        last = repair.last
        reached = last.broke is not None and last.broke.reached
        about: dict[str, Any] = {"item_id": held.item_id, "part_id": part_id, "reached": reached}
        card = await raise_stuck(session, of, name, repair_id, title, does=does, **about)
        stuck = {"tries": done.tries, "version": version, "decision_id": card, "journal": last.journal}
        await end(session, repair_id, "stuck", **stuck)
    return card
