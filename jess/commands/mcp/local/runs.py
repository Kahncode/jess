"""
The run a local server has (tech §1.4, §1.6, §5.2): one of its own, that holds none of Jess's tools and nothing of yours.

It gets its package, its folder, the variables its configuration names, a placeholder for each key, and a way out to the
hosts on its card alone. Every start gives `secrets` the hosts anew, so what you allowed on a card counts from the next.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError
from jess.commands.library.at_the_index import run_of_its_own
from jess.commands.mcp.local.folders import folder_of, turn_of
from jess.commands.mcp.local.packages import Wanted, installed, program
from jess.commands.mcp.local.process import LocalSession, SandboxTransport, at_work
from jess.commands.mcp.telling import held_keys, tell_secrets
from jess.commands.mcp.views import read_package_row, read_server_row
from jess.commands.runs.leases import HeldRun
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.reached import record_reached
from jess.commands.secrets.refusals import ServerRefusedError
from jess.commands.workspaces.folder import Folder, Held
from jess.commands.workspaces.way_out import way_out
from jess.db.mcp_models import McpPackageRow
from jess.db.user import require_user
from jess.library.bench import Bench
from jess.sandbox.client import Ended, Limits, OnMessage, Program
from jess.sandbox.running import run_program
from shared.core.logging import get_logger
from shared.egress_contract import Reach, RunKey, StartEgress
from shared.mcp_contract import McpRefusal, mcp_connection
from shared.sandbox_frames import Reason

# As long and as much as any run may have: one that isn't used ends well before (`kept`)
LIMITS = Limits(seconds=1800, memory_mb=1024, processes=200, files_mb=512)
MOST_KEPT_BYTES = 32 * 1024 * 1024
# What its run is about, in `runs.state`: how what it reached is known as its own (`reached`)
SERVER = "mcp_server"
# The hosts it was started with, whatever you allowed since
HOSTS = "mcp_hosts"
_HOME = "home/"
# In the place of a key that may go nowhere yet: the server starts, and is refused where it asks
_NO_KEY = "jess-placeholder-of-a-key-that-goes-nowhere"


class NotAcceptedError(CommandError):
    code = "not_accepted"

    def __init__(self) -> None:
        super().__init__("You haven't said yes yet to what this runs")


@dataclass(frozen=True)
class _Its:
    """All that a start needs, read once."""

    name: str
    user: UUID
    wanted: Wanted
    lock: str
    start: dict[str, object]
    hosts: list[str]
    # By the variable each is in
    keys: dict[str, UUID]

    def egress(self, held: HeldRun, connection: str) -> StartEgress:
        """With no host too: what it asks for is then refused, and known."""
        reach = Reach.NAMED if self.hosts else Reach.NONE
        keys = [RunKey(secret_id=each, connection=connection) for each in self.keys.values()] if self.hosts else []
        return StartEgress(
            user=self.user, lease=held.lease(), reach=reach, jess_tools=False, hosts=self.hosts, keys=keys
        )


@asynccontextmanager
async def started(bench: Bench, server_id: UUID) -> AsyncIterator[LocalSession]:
    """
    The server, in a run of its own, until the block ends: then its process does, and its folder is kept.

    NotAcceptedError: you accepted no version. ServerRefusedError: it has no key yet. ServerBusyError: another run has it.
    """
    async with turn_of(bench.record.database, server_id), _started(bench, server_id) as session:
        yield session


@asynccontextmanager
async def _started(bench: Bench, server_id: UUID) -> AsyncIterator[LocalSession]:
    async with bench.record.transaction() as session:
        client = bench.client.outside_run()
        its = await _read(session, client, server_id)
        await tell_secrets(session, client, server_id)
    packages = await installed(bench, its.wanted, its.lock)
    folder = folder_of(server_id)
    before = await asyncio.to_thread(folder.read)
    files = packages | {f"{_HOME}{name}": content for name, content in before.files.items()}
    about = {SERVER: str(server_id), HOSTS: its.hosts}
    try:
        async with run_of_its_own(bench, f"Ran {its.name}", about) as held:
            async with way_out(held, its.egress(held, mcp_connection(server_id))) as out:
                names = {variable: f"JESS_KEY_{number}" for number, variable in enumerate(its.keys)}
                files["start.json"] = json.dumps(its.start | {"keys": names}).encode()
                values = {names[each]: out.placeholders.get(key, _NO_KEY) for each, key in its.keys.items()}
                asked = Program(program("serve"), files, values, LIMITS, out.token)

                async def start(heard: OnMessage, lines: AsyncIterator[bytes]) -> Ended:
                    return await run_program(asked, for_chat=bench.for_chat, on_message=heard, says=lines)

                transport = SandboxTransport(start)
                async with at_work(transport) as working:
                    yield working
            if transport.ended is not None:
                await asyncio.to_thread(_keep, folder, before, transport.ended)
    finally:
        async with bench.record.transaction() as session:
            await record_reached(session, bench.client.outside_run())


async def _read(session: AsyncSession, client: SecretsClient, server_id: UUID) -> _Its:
    server, row = await read_server_row(session, server_id), await read_package_row(session, server_id)
    if row.version is None or row.lock is None:
        raise NotAcceptedError
    held = {name: each.id for name, each in (await held_keys(session, client, row)).items()}
    if held.keys() != set(row.keys):
        raise ServerRefusedError(McpRefusal.NOT_SIGNED_IN, mcp_connection(server_id))
    wanted = wanted_of(row)
    start: dict[str, object] = {"ecosystem": row.ecosystem, "package": row.name, "program": row.program}
    start |= {"arguments": row.arguments, "variables": row.variables}
    return _Its(server.name, await require_user(session), wanted, row.lock, start, row.hosts, held)


def wanted_of(row: McpPackageRow) -> Wanted:
    return Wanted("node" if row.ecosystem == "node" else "python", row.name, row.asked)


def _keep(folder: Folder, before: Held, ended: Ended) -> None:
    """What it changed. Nothing of it when the whole is more than such a folder may hold: it stays as it was."""
    if ended.reason is not Reason.FINISHED:
        return
    now = {name.removeprefix(_HOME): each for name, each in ended.files.items() if name.startswith(_HOME)}
    now.pop("", None)
    if sum(map(len, now.values())) > MOST_KEPT_BYTES:
        get_logger().warning("A local server's folder is over its limit, so what it changed isn't kept")
        return
    folder.change(
        {name: each for name, each in now.items() if before.files.get(name) != each}, before.files.keys() - now
    )
