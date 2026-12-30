"""
A local server at work (tech §5.2): the MCP client over the lines its program reads and writes in the sandbox.

Its session is the one of `jess.commands.mcp.client`, so its tools are listed and pinned as any other's. One that hangs
or stops ends the call it was asked for with an error that says which, and nothing else of the run.
"""

import asyncio
import contextlib
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any, Unpack, override

import anyio
from anyio.streams.memory import MemoryObjectSendStream
from fastmcp.client import Client
from fastmcp.client.transports import ClientTransport
from fastmcp.client.transports.base import SessionKwargs, TransportOptions
from mcp import ClientSession
from mcp.shared.message import SessionMessage
from mcp_types import CallToolResult, jsonrpc_message_adapter

from jess.commands.mcp.client import LIST_SECONDS, USE_SECONDS, ServerFailedError, Session, ToolRefusedError
from jess.commands.mcp.pins import ListedTool
from jess.commands.refused import CommandError
from jess.sandbox.client import Ended, OnMessage
from shared.core.logging import get_logger

# From the program's lines to its end
type Start = Callable[[OnMessage, AsyncIterator[bytes]], Awaitable[Ended]]
# To end by itself, once told: `programs/serve.py` gives it half of this, then its files come back
_ENDS_WITHIN_SECONDS = 15


class ServerStoppedError(ServerFailedError):
    code = "server_stopped"

    def __init__(self) -> None:
        CommandError.__init__(self, "The service's program stopped before it answered")


class ServerSilentError(ServerFailedError):
    code = "server_silent"

    def __init__(self) -> None:
        CommandError.__init__(self, "The service's program didn't answer in time, so I stopped it")


class SandboxTransport(ClientTransport):
    """Its lines, as the client's messages. `ended`: how its program did, once it has."""

    # Such a server speaks to one client from its first line to its last
    legacy_only = True

    def __init__(self, start: Start) -> None:
        self._start = start
        self._running: asyncio.Task[Ended] | None = None
        # Told to end while it was at work
        self._told = False

    @property
    def stopped(self) -> bool:
        """It ended by itself, before it was told to."""
        return self._running is not None and self._running.done() and not self._told

    @property
    def ended(self) -> Ended | None:
        done = self._running is not None and self._running.done() and not self._running.cancelled()
        return self._running.result() if done and self._running and self._running.exception() is None else None

    @property
    def failed(self) -> BaseException | None:
        """What kept the sandbox from running it."""
        done = self._running is not None and self._running.done() and not self._running.cancelled()
        return self._running.exception() if done and self._running else None

    @override
    @asynccontextmanager
    async def connect_session(
        self, *, transport_options: TransportOptions | None = None, **session_kwargs: Unpack[SessionKwargs]
    ) -> AsyncGenerator[ClientSession]:
        said, hears = anyio.create_memory_object_stream[SessionMessage | Exception](16)
        says, to_say = anyio.create_memory_object_stream[SessionMessage](16)

        async def lines() -> AsyncIterator[bytes]:
            async for message in to_say:
                yield message.message.model_dump_json(by_alias=True, exclude_unset=True).encode()
            # It is over: an empty line says so
            yield b""

        self._running = asyncio.create_task(self._run(said, lines()))
        kind = (transport_options or TransportOptions()).session_class
        try:
            async with kind(hears, says, **session_kwargs) as session:
                yield session
        finally:
            says.close()
            hears.close()
            await self._end()
            to_say.close()

    async def _run(
        self, said: MemoryObjectSendStream[SessionMessage | Exception], lines: AsyncIterator[bytes]
    ) -> Ended:
        async def heard(line: bytes) -> None:
            try:
                message = jsonrpc_message_adapter.validate_json(line, by_name=False)
            except ValueError:
                return  # some print other things there: they are no answer
            with contextlib.suppress(anyio.BrokenResourceError, anyio.ClosedResourceError):
                await said.send(SessionMessage(message))

        # Closed with the program: whoever waits for an answer learns that none will come
        async with said:
            return await self._start(heard, lines)

    async def _end(self) -> None:
        assert self._running is not None  # noqa: S101 - started above
        self._told = not self._running.done()
        try:
            async with asyncio.timeout(_ENDS_WITHIN_SECONDS):
                await asyncio.shield(self._running)
        except TimeoutError:
            pass
        except Exception as error:  # noqa: BLE001 - `failed` has it, for who asked
            get_logger().info("A local server's program couldn't be run", error=type(error).__name__)
        finally:
            if not self._running.done():
                self._running.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await self._running


class LocalSession(Session):
    """As any server's, where what goes wrong is told apart."""

    def __init__(self, client: Client[Any], transport: SandboxTransport) -> None:
        super().__init__(client)
        self._transport = transport
        # Nothing more can be asked of it
        self.is_over = False

    @override
    async def tools(self) -> tuple[ListedTool, ...]:
        async with self._told_apart(LIST_SECONDS):
            return await super().tools()

    @override
    async def use(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        async with self._told_apart(USE_SECONDS):
            return await super().use(name, arguments)

    @asynccontextmanager
    async def _told_apart(self, seconds: float) -> AsyncIterator[None]:
        try:
            async with asyncio.timeout(seconds):
                yield
        except ToolRefusedError:
            raise
        except TimeoutError:
            self.is_over = True
            raise ServerSilentError from None
        except Exception as error:  # noqa: BLE001 - whatever it is, the server is why
            self.is_over = True
            raise why(self._transport, error) from None


def why(transport: SandboxTransport, error: Exception) -> CommandError:
    """What to say of it: never the server's own words."""
    if isinstance(transport.failed, CommandError):
        return transport.failed
    if isinstance(error, CommandError):
        return error
    get_logger().warning("A local server's answer can't be used", error=type(error).__name__)
    return ServerStoppedError() if transport.stopped else ServerFailedError()


@asynccontextmanager
async def at_work(transport: SandboxTransport) -> AsyncIterator[LocalSession]:
    """From its first line to its last. Raises for one that doesn't start as such a server does."""
    client = Client(transport, init_timeout=LIST_SECONDS)
    connected = False
    try:
        async with client:
            connected = True
            yield LocalSession(client, transport)
    except Exception as error:
        if connected:
            raise
        silent = isinstance(error, TimeoutError) or "timed out" in str(error).lower()
        raise (ServerSilentError() if silent else why(transport, error)) from None
