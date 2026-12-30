"""
One process of a local server for a run (tech §5.2): started at its first use, ended with the run.

It ends before that when it isn't used for a minute, and starts again at its next use: it holds one of the sandbox's few
places, which another program of this very run may wait for. It ends within seconds when another run waits for the same
server, whose folder one process has at a time.
"""

import asyncio
import contextlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from mcp_types import CallToolResult
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from jess.commands.mcp.client import Server, Session
from jess.commands.mcp.local.folders import is_waited_for
from jess.commands.mcp.local.process import LocalSession
from jess.commands.mcp.local.runs import started
from jess.commands.mcp.pins import ListedTool
from jess.commands.runs.leases import AT_ITS_END
from jess.commands.secrets.client import SecretsClient
from jess.db.time_models import Run
from jess.jobs import Work
from jess.library.bench import Bench
from shared.core.logging import get_logger
from shared.mcp_contract import McpUse

IDLE_SECONDS = 60
# How often one that isn't used looks whether another run waits for it
LOOKS_EVERY_SECONDS = 2


@dataclass
class _Kept:
    """Opened and closed by one task: the client's session belongs to the task that opened it."""

    bench: Bench
    server_id: UUID
    ready: asyncio.Future[LocalSession] = field(default_factory=lambda: asyncio.get_running_loop().create_future())
    over: asyncio.Event = field(default_factory=asyncio.Event)
    users: int = 0
    task: asyncio.Task[None] | None = None
    idle: asyncio.TimerHandle | None = None

    async def live(self) -> None:
        try:
            async with started(self.bench, self.server_id) as session:
                if not self.ready.done():
                    self.ready.set_result(session)
                await self._until_over()
        except Exception as error:
            if self.ready.done():
                raise
            self.ready.set_exception(error)

    async def _until_over(self) -> None:
        while not self.over.is_set():
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(LOOKS_EVERY_SECONDS):
                    await self.over.wait()
            # Asked again after the look: a call may have come meanwhile
            if self.users == 0 and await self._is_waited_for() and self.users == 0:
                self.over.set()

    async def _is_waited_for(self) -> bool:
        try:
            return await is_waited_for(self.bench.record.database, self.server_id)
        except SQLAlchemyError:
            return False  # it goes on, and what it wrote is kept at its end

    @property
    def is_good(self) -> bool:
        going = self.task is not None and not self.task.done() and not self.over.is_set()
        return going and not (self.ready.done() and self.ready.exception() is None and self.ready.result().is_over)

    async def end(self) -> None:
        self.over.set()
        if self.idle is not None:
            self.idle.cancel()
        if self.task is not None:
            if not self.ready.done():
                self.task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self.task


_KEPT: dict[tuple[UUID, UUID], _Kept] = {}
# Until each is done, also one that another took the place of: a loop holds its tasks weakly
_TASKS: set[asyncio.Task[None]] = set()


class _Allowed(Session):
    """A server in the sandbox, each use of which `secrets` allows first: it is held to no less than one on the web."""

    def __init__(self, session: LocalSession, client: SecretsClient, server: Server) -> None:
        self._session, self._secrets, self._server = session, client, server

    async def tools(self) -> tuple[ListedTool, ...]:
        return await self._session.tools()

    async def use(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        asked = McpUse(user=self._server.user, connection=self._server.connection, name=name, arguments=arguments)
        await self._secrets.allow_mcp(asked)
        with self._secrets.making():
            return await self._session.use(name, arguments)


@asynccontextmanager
async def local_session(work: Work, client: SecretsClient, server: Server) -> AsyncIterator[Session]:
    """That of the run `client` is for, or one for this block alone when it is for none: your own request, or your yes."""
    run_id, plain = client.run_id, client.without_effect()
    bench = Bench(work.outside_run(), plain, await _for_chat(work, run_id), run_id)
    if run_id is None:
        async with started(bench, server.id) as session:
            yield _Allowed(session, client, server)
        return
    kept = _kept_for(run_id, bench, server.id)
    kept.users += 1
    if kept.idle is not None:
        kept.idle.cancel()
    try:
        # Shielded: another call of the run may wait for the same start
        yield _Allowed(await asyncio.shield(kept.ready), client, server)
    finally:
        kept.users -= 1
        if not kept.is_good:
            kept.over.set()
        elif kept.users == 0:
            kept.idle = asyncio.get_running_loop().call_later(IDLE_SECONDS, kept.over.set)


def _kept_for(run_id: UUID, bench: Bench, server_id: UUID) -> _Kept:
    there = _KEPT.get((run_id, server_id))
    if there is None or not there.is_good:
        if there is not None:
            there.over.set()
        there = _KEPT[run_id, server_id] = _Kept(bench, server_id)
        there.task = asyncio.create_task(there.live())
        _TASKS.add(there.task)
        there.task.add_done_callback(_done)
    return there


def _done(task: asyncio.Task[None]) -> None:
    _TASKS.discard(task)
    if not task.cancelled() and (error := task.exception()) is not None:
        # What was asked of it got its own answer: this came after
        get_logger().warning("A local server didn't end well", error=type(error).__name__)


async def _for_chat(work: Work, run_id: UUID | None) -> bool:
    if run_id is None:
        return True  # you wait for it
    async with work.outside_run().transaction() as session:
        return (await session.execute(select(Run.chat_id).where(Run.id == run_id))).scalar_one_or_none() is not None


async def end_with(run_id: UUID) -> None:
    """The run ended: so do its servers."""
    mine = [_KEPT.pop(each) for each in list(_KEPT) if each[0] == run_id]
    await asyncio.gather(*(each.end() for each in mine))


AT_ITS_END.append(end_with)
