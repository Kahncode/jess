"""
Sends the MCP client's requests to their server, and to nowhere else, with its key or its token (tech §1.5, §5.2).

The answer is passed on as it arrives, without the secret, even when the server repeats it. Redirects aren't followed.
A server that refuses the secret is asked once more with a new token, then its sign-in has ended.
"""

from dataclasses import dataclass
from http import HTTPStatus
from uuid import UUID

import httpx2
from starlette.concurrency import run_in_threadpool

from jess_secrets.broker import MAX_RESPONSE_BYTES, address_of, masked_headers, no_answer
from jess_secrets.effects import AllowedEffects
from jess_secrets.errors import EffectNotAllowedError, RefusedAddressError
from jess_secrets.mcp.access import McpAccess
from jess_secrets.mcp.errors import McpRefusedError
from jess_secrets.mcp.requests import Checked, checked, checked_use
from jess_secrets.mcp.servers import McpServers, on_the_web
from jess_secrets.runs import RevokedRuns
from jess_secrets.streaming import StreamedAnswer
from shared.core.logging import get_logger
from shared.mcp_contract import McpRefusal, McpRequest, McpServer, McpUse, Way
from shared.stream_contract import StreamHead

# As long as a tool may take to begin its answer
_TIMEOUT_SECONDS = 120


@dataclass(frozen=True)
class _Outgoing:
    request: McpRequest
    server: McpServer
    asked: Checked
    url: httpx2.URL
    host: str


class McpBroker:
    def __init__(self, servers: McpServers, access: McpAccess) -> None:
        self._servers = servers
        self._access = access
        self._vault = access.vault
        self._runs = RevokedRuns(access.vault.path)
        self._effects = AllowedEffects(access.vault.path)

    async def stream(self, request: McpRequest) -> StreamedAnswer:
        self._vault.check_open()
        server = await run_in_threadpool(self._servers.of, request.user, request.connection)
        url, host = address_of(request.url)
        if host != address_of(on_the_web(server))[1]:
            get_logger().warning("Refused to send a secret", connection=request.connection, host=host)
            raise RefusedAddressError
        asked = checked(request, server)
        await run_in_threadpool(self._runs.check, request.run)
        if asked.acts:
            if request.effect is None:
                raise EffectNotAllowedError
            # Once for each request `jess` asks for: a grant is used up even if the server then never answers
            await run_in_threadpool(self._effects.take, request, request.effect)
        secret = await self._access.current(server, host)
        out = _Outgoing(request, server, asked, url, host)
        answer = await self._send(out, secret)
        if answer.status_code == HTTPStatus.UNAUTHORIZED:
            await answer.aclose()
            secret = await self._again(server, host, secret)
            answer = await self._send(out, secret)
            if answer.status_code == HTTPStatus.UNAUTHORIZED:
                await answer.aclose()
                raise McpRefusedError(McpRefusal.ENDED, server.connection)
        value = secret[1] if secret else None
        head = StreamHead(status=answer.status_code, headers=masked_headers(answer, value))
        return StreamedAnswer(answer, head, value, connection=request.connection, limit=MAX_RESPONSE_BYTES)

    def allow(self, use: McpUse) -> None:
        """
        One use of a server in the sandbox, which never comes through here: raise unless it may be made.

        Held to what any other is: a tool you picked, a run that still goes on, and your yes or your rule for an action.
        """
        self._vault.check_open()
        server = self._servers.of(use.user, use.connection)
        if server.way is not Way.LOCAL:
            raise RefusedAddressError
        acts = checked_use(use, server)
        self._runs.check(use.run)
        if acts:
            if use.effect is None:
                raise EffectNotAllowedError
            self._effects.take(use, use.effect)

    async def _again(self, server: McpServer, host: str, refused: tuple[UUID, str] | None) -> tuple[UUID, str]:
        if server.way is Way.KEY:
            raise McpRefusedError(McpRefusal.KEY_REFUSED, server.connection)
        renewed = await self._access.current(server, host, refused=refused[1]) if refused else None
        if renewed is None:  # it let anyone in until now
            raise McpRefusedError(McpRefusal.ENDED, server.connection)
        return renewed

    async def _send(self, out: _Outgoing, secret: tuple[UUID, str] | None) -> httpx2.Response:
        headers, server, connection = dict(out.asked.headers), out.server, out.request.connection
        # At the last moment, for each request that leaves
        await run_in_threadpool(self._runs.check, out.request.run)
        if secret is not None:
            secret_id, value = secret
            as_key = server.way is Way.KEY
            name, prefix = (server.key_header, server.key_prefix) if as_key else ("Authorization", "Bearer ")
            headers = {key: text for key, text in headers.items() if key != name.lower()} | {name: f"{prefix}{value}"}
            run = out.request.run.run if out.request.run else None
            await run_in_threadpool(self._vault.record_use, secret_id, connection=connection, run=run, host=out.host)
        with no_answer(connection):
            http, body = self._access.http, out.asked.body or None
            sent = http.build_request(
                out.request.method, out.url, headers=headers, content=body, timeout=_TIMEOUT_SECONDS
            )
            return await http.send(sent, stream=True)
