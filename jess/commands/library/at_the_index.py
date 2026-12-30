"""
A run of its own that reaches a package index and nothing else (D163): it has no tool, no key and nothing of yours.

What looks up or installs packages runs in one, for the script library and for the MCP servers in the sandbox alike.
"""

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager, suppress
from dataclasses import replace
from typing import Any

from jess.commands.layer import CommandError
from jess.commands.library.published import PackageRefusedError
from jess.commands.runs.leases import HeldRun, NewRun, RunKind, finish, hold, open_run
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.workspaces.way_out import way_out
from jess.db.user import require_user
from jess.library.bench import Bench
from jess.sandbox.client import Ended, Program
from shared.egress_contract import Reach, StartEgress
from shared.forward_contract import RevokeRun
from shared.sandbox_frames import Reason

_SAID_LENGTH = 2_000


async def at_the_index(bench: Bench, program: Program, hosts: Sequence[str], *, does: str) -> Ended:
    """Runs it to its end. `PackageRefusedError`, with what it said, when it failed. `does`: what its run did, in words."""
    async with run_of_its_own(bench, does) as held:
        async with held.record.transaction() as session:
            user = await require_user(session)
        asked = StartEgress(user=user, lease=held.lease(), reach=Reach.NAMED, jess_tools=False, hosts=list(hosts))
        async with way_out(held, asked) as out:
            ended = await bench.run(replace(program, environment=out.environment, way_out=out.token))
        if ended.reason is not Reason.FINISHED:
            msg = f"Getting the packages met a limit: {ended.reason}"
            raise PackageRefusedError(msg)
        if ended.exit_code != 0:
            said = ended.err.decode("utf-8", "replace").replace("\0", "").strip()
            # After what uv says on its way
            why = said[max(said.find("error: "), 0) :]
            msg = f"The packages can't be had as asked: {why[:_SAID_LENGTH]}"
            raise PackageRefusedError(msg)
    return ended


@asynccontextmanager
async def run_of_its_own(bench: Bench, does: str, state: dict[str, Any] | None = None) -> AsyncIterator[HeldRun]:
    """A run of no tool, recorded with how it ended, whose way out closes with it. `state`: what it is about, kept."""
    parent = bench.run_id
    new = NewRun(RunKind.AGENT, "background" if parent is None else "run", parent_run_id=parent, state=state)
    async with bench.record.transaction() as session:
        run_id = await open_run(session, new)
    async with hold(bench.record, bench.client, run_id) as held:
        try:
            yield held
        except CommandError as error:
            await finish(held, Outcome(result=RunResult.FAILED, output=str(error)), state)
            raise
        else:
            await finish(held, Outcome(result=RunResult.SILENT, output=does), state)
        finally:
            # Its lease ends it too, should `secrets` not answer
            with suppress(CommandError):
                await held.client.outside_run().revoke_run(RevokeRun(run=held.id, token=held.fence.token))
