"""
A model's call in a run of its own, for the run that waits for it: apart from what that one read (tech §1.3).

It has no tool. Clean, it is told nothing of someone else's words, whatever the run that asks has read, so what it writes
may be used. Tainted, it reads them and does nothing else.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from jess.commands.layer import CommandError
from jess.commands.runs.leases import HeldRun, NewRun, RunKind, finish, hold, open_run
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.fencing import RunStoppedError


@asynccontextmanager
async def run_apart(asking: HeldRun, *, tainted: bool = False) -> AsyncIterator[HeldRun]:
    """Whoever opens it says how it ended, with `finish`. An error ends it as failed."""
    async with asking.work().transaction() as session:
        run_id = await open_run(session, NewRun(RunKind.MODEL, "run", parent_run_id=asking.id, tainted=tainted))
    async with hold(asking.record, asking.client, run_id) as held:
        try:
            yield held
        except RunStoppedError:
            raise
        except Exception as error:
            said = str(error) if isinstance(error, CommandError) else type(error).__name__
            await finish(held, Outcome(result=RunResult.FAILED, output=said))
            raise
