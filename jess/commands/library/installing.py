"""
Installing what the library's scripts need (D163), in runs of the sandbox of their own.

Such a run reaches the package index alone, and holds the project's two files: no code of the library, nothing of yours.
Its own `runs` row has no tool, no key and no grant. It takes wheels only, so no code of a package runs in it, and what
it answers is uv's and the index's word. `published` decides on that word, here.

- `with_packages`: the library with its lock made again, once its modules need other packages.
- `vet`: a lock you changed by hand, held to the same rules.
- `installed`: the packages of a lock, from those kept (`jess.commands.workspaces.packages`), or installed when they aren't there, as after a restore.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime

from jess.commands.layer import CommandError
from jess.commands.library import published
from jess.commands.library.published import (
    BadLockError,
    PackageRefusedError,
    beyond_base,
    judge,
    locked,
    required,
    with_required,
)
from jess.commands.runs.leases import HeldRun, NewRun, RunKind, finish, hold, open_run
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.workspaces import packages
from jess.commands.workspaces.way_out import way_out
from jess.db.user import require_user
from jess.library import ruling, toolbox
from jess.library.bench import Bench
from jess.library.checks import command
from jess.library.described import packages_of
from jess.library.tree import LOCK, PROJECT, Tree, is_module
from jess.sandbox.client import Ended, Limits, Program
from shared.egress_contract import Reach, StartEgress
from shared.forward_contract import RevokeRun
from shared.sandbox_frames import Reason

LIMITS = Limits(seconds=600, memory_mb=1024, processes=200, files_mb=512)
_SAID_LENGTH = 2_000
_REPORT = "report.json"


async def with_packages(bench: Bench, tree: Tree) -> Tree:
    """The library with what its modules need, locked. The same when they need nothing else than before."""
    wanted = beyond_base(packages_of(tree))
    if wanted == beyond_base(required(tree)):
        return tree
    now = {**tree, PROJECT: with_required(tree, wanted)}
    return {**now, LOCK: await _looked_up(bench, now, relock=True)}


async def vet(bench: Bench, tree: Tree) -> None:
    """Refuse a lock that no `with_packages` made, such as one you changed by hand, by the same rules."""
    if beyond_base(required(tree)):
        await _looked_up(bench, tree, relock=False)


async def installed(bench: Bench, tree: Tree) -> dict[str, bytes]:
    """What goes beside the library: the files of `packages/`, as the lock has them, and what Jess writes for scripts."""
    beside = await _packages(bench, tree)
    # Its types take seconds to read, so only for a library whose modules name it: `needs.py`, Jess's own, always does
    if any(b"jess" in content for path, content in tree.items() if is_module(path)):
        beside = {**beside, toolbox.PATH: toolbox.toolbox()}
    if any(ruling.is_rule(content) for path, content in tree.items() if is_module(path)):
        beside = {**beside, ruling.PATH: ruling.contract()}
    return beside


async def _packages(bench: Bench, tree: Tree) -> dict[str, bytes]:
    """None is needed beside what the sandbox's image has: empty."""
    if not beyond_base(required(tree)):
        return {}
    if (there := await asyncio.to_thread(packages.kept, tree)) is not None:
        return there
    locked(tree)
    ended = await _in_a_run(bench, tree, "install", published.INDEX, does="Installed packages")
    files = {path: content for path, content in ended.files.items() if path.startswith("packages/")}
    if not files:
        msg = "The packages were installed, and nothing came back"
        raise PackageRefusedError(msg)
    await asyncio.to_thread(packages.keep, tree, files)
    return files


async def _looked_up(bench: Bench, tree: Tree, *, relock: bool) -> bytes:
    now = datetime.now(UTC)
    before = (now - published.MIN_AGE).isoformat(timespec="seconds") if relock else ""
    ended = await _in_a_run(bench, tree, "lock", published.INDEX, before, does="Looked up packages")
    made = {**tree, LOCK: ended.files.get(LOCK, b"")}
    judge(made, ended.files.get(_REPORT, b""), now)
    return made[LOCK]


async def _in_a_run(bench: Bench, tree: Tree, program: str, *arguments: str, does: str) -> Ended:
    if LOCK not in tree or PROJECT not in tree:
        msg = f"The library has no {PROJECT} or no {LOCK}"
        raise BadLockError(msg)
    async with _run(bench, does) as held:
        async with held.record.transaction() as session:
            user = await require_user(session)
        asked = StartEgress(
            user=user,
            lease=held.lease(),
            reach=Reach.NAMED,
            jess_tools=False,
            hosts=list(published.HOSTS),
        )
        async with way_out(held, asked) as out:
            files = {path: tree[path] for path in (PROJECT, LOCK)}
            ended = await bench.run(
                Program(command(program, *arguments), files, out.environment, limits=LIMITS, way_out=out.token)
            )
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
async def _run(bench: Bench, does: str) -> AsyncIterator[HeldRun]:
    """A run of no tool, recorded with how it ended, whose way out closes with it."""
    parent = bench.run_id
    new = NewRun(RunKind.AGENT, "background" if parent is None else "run", parent_run_id=parent)
    async with bench.record.transaction() as session:
        run_id = await open_run(session, new)
    async with hold(bench.record, bench.client, run_id) as held:
        try:
            yield held
        except CommandError as error:
            await finish(held, Outcome(result=RunResult.FAILED, output=str(error)))
            raise
        else:
            await finish(held, Outcome(result=RunResult.SILENT, output=does))
        finally:
            # Its lease ends it too, should `secrets` not answer
            with suppress(CommandError):
                await held.client.outside_run().revoke_run(RevokeRun(run=held.id, token=held.fence.token))
