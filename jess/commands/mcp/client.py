"""
The MCP client (tech §5.2): the one Pydantic AI uses, with every request sent by `secrets`.

It holds no key and no token, and reaches nothing by itself. A server speaks streamable HTTP or the older SSE: the
first list finds out which. What it asks of Jess (a model's answer, a question to you, files) isn't offered to it.
"""

import base64
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, Literal, override
from uuid import UUID

import httpx2
from fastmcp.client import Client
from fastmcp.client.transports import SSETransport, StreamableHttpTransport
from mcp.shared.exceptions import MCPError
from mcp_types import INVALID_PARAMS, METHOD_NOT_FOUND, CallToolResult

from jess.commands.layer import CommandError
from jess.commands.mcp.pins import ListedTool, listed_tools
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import NoAnswerError
from jess.commands.secrets.streaming import OpenedStream
from jess.db.fencing import RunStoppedError
from shared.core.logging import get_logger
from shared.mcp_contract import McpRequest

# `api`: none of these, but what its description says (`jess.commands.mcp.apis`)
type Transport = Literal["http", "sse", "api"]
# To connect and list; and for one use of a tool
LIST_SECONDS, USE_SECONDS = 60, 180
_MAX_PAGES = 20
_REFUSED = frozenset({INVALID_PARAMS, METHOD_NOT_FOUND})


class ServerFailedError(CommandError):
    """It answered, and not as an MCP server does. Never its own words: they are someone else's."""

    status = 502
    code = "server_failed"

    def __init__(self) -> None:
        super().__init__("The service didn't answer as it should")


class ToolRefusedError(CommandError):
    code = "tool_refused"

    def __init__(self) -> None:
        super().__init__("The service doesn't take these arguments")


@dataclass(frozen=True)
class Server:
    """Where a connection goes. `transport`: None until its first list. `address`: None for one in the sandbox, and an API."""

    id: UUID
    user: UUID
    connection: str
    address: str | None
    transport: Transport | None


@dataclass(frozen=True)
class Listing:
    tools: tuple[ListedTool, ...]
    transport: Transport | None


class Session:
    """A server at work: its list, and its tools."""

    def __init__(self, client: Client[Any]) -> None:
        self._client = client

    async def tools(self) -> tuple[ListedTool, ...]:
        return listed_tools(await self._client.list_tools(max_pages=_MAX_PAGES))

    async def use(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        """ToolRefusedError: it takes no such call, so it did nothing."""
        try:
            return await self._client.call_tool_mcp(name, arguments, timeout=USE_SECONDS)
        except MCPError as error:
            if error.error.code in _REFUSED:
                raise ToolRefusedError from None
            raise


async def list_tools(secrets: SecretsClient, server: Server) -> Listing:
    """
    What the server offers now, and what it speaks.

    ServerRefusedError: it wants a new sign-in or another key. NoAnswerError, ServerFailedError: it may work later.
    """
    ways: tuple[Transport, ...] = (server.transport,) if server.transport else ("http", "sse")
    for transport in ways:
        try:
            async with session(secrets, server, transport) as opened:
                return Listing(await opened.tools(), transport)
        except ServerFailedError:
            if transport == ways[-1]:
                raise
    raise ServerFailedError


@asynccontextmanager
async def session(secrets: SecretsClient, server: Server, transport: Transport) -> AsyncIterator[Session]:
    """Of one on the web. The others are those of `jess.commands.mcp.local` and `jess.commands.mcp.apis`."""
    if server.address is None:
        raise ServerFailedError
    road = _Road(secrets, server)
    kind = StreamableHttpTransport if transport == "http" else SSETransport
    client = Client(kind(server.address, httpx_client_factory=road.client), timeout=LIST_SECONDS)
    try:
        async with client:
            yield Session(client)
    except CommandError, RunStoppedError:
        raise
    except Exception as error:  # noqa: BLE001 - whatever it is, the server is why
        # What stopped a request is the reason: the library has words of its own for it
        if road.stopped is not None:
            raise road.stopped from None
        get_logger().warning(
            "A server's answer can't be used", connection=server.connection, error=type(error).__name__
        )
        raise ServerFailedError from None


class _Road(httpx2.AsyncBaseTransport):
    """Under the library, so no request of it leaves another way."""

    def __init__(self, secrets: SecretsClient, server: Server) -> None:
        self._secrets, self._server = secrets, server
        self.stopped: CommandError | RunStoppedError | None = None

    def client(
        self,
        headers: dict[str, str] | None = None,
        timeout: httpx2.Timeout | None = None,  # noqa: ARG002 - the library's names
        auth: httpx2.Auth | None = None,  # noqa: ARG002
        **_: Any,  # noqa: ANN401
    ) -> httpx2.AsyncClient:
        """The library's factory: its authentication, its redirects and its time limits are none of ours."""
        return httpx2.AsyncClient(transport=self, headers=headers, follow_redirects=False, timeout=None)

    @override
    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        content = await request.aread()
        asked = McpRequest.model_validate(
            {
                "user": self._server.user,
                "connection": self._server.connection,
                "method": request.method,
                "url": str(request.url),
                "headers": dict(request.headers),
                # Encoded: the contract's type decodes it
                "body": base64.b64encode(content),
            }
        )
        try:
            opened = await self._secrets.stream_mcp(asked, acts=self._secrets.acting and _calls_a_tool(content))
        except (CommandError, RunStoppedError) as error:
            # The first is the reason: what follows it is only the end of the session
            self.stopped = self.stopped or error
            raise
        return httpx2.Response(opened.head.status, headers=opened.head.headers, stream=_Body(opened))


class _Body(httpx2.AsyncByteStream):
    def __init__(self, opened: OpenedStream) -> None:
        self._opened = opened

    @override
    async def __aiter__(self) -> AsyncIterator[bytes]:
        try:
            async for chunk in self._opened.chunks():
                yield chunk
        except NoAnswerError:
            words = "The answer was cut"
            raise httpx2.ReadError(words) from None

    @override
    async def aclose(self) -> None:
        await self._opened.aclose()


def _calls_a_tool(content: bytes) -> bool:
    try:
        message = json.loads(content)
    except ValueError:
        return False
    return isinstance(message, dict) and message.get("method") == "tools/call"
