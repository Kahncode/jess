"""
Asks an API you connected from its description for one of the operations you picked, and for nothing else (tech §5.8).

`jess` gives a name and arguments, never an address: the request is written here (`shared.api_requests`), from what was
kept when you picked it. An action leaves only as the effect you allowed. Redirects aren't followed, and the key is never
in what comes back, even when the service repeats it.
"""

from http import HTTPStatus
from uuid import UUID

import httpx2
from starlette.concurrency import run_in_threadpool

from jess_secrets.broker import masked_headers, no_answer, whole_body
from jess_secrets.effects import AllowedEffects
from jess_secrets.errors import EffectNotAllowedError, RefusedAddressError
from jess_secrets.mcp.access import McpAccess
from jess_secrets.mcp.errors import McpRefusedError
from jess_secrets.mcp.requests import checked_use
from jess_secrets.mcp.servers import McpServers
from jess_secrets.runs import RevokedRuns
from jess_secrets.streaming import MASK
from shared.api_contract import Api
from shared.api_requests import BadArgumentsError, Composed, composed, with_key
from shared.core.logging import get_logger
from shared.forward_contract import ForwardResponse
from shared.mcp_contract import McpRefusal, McpServer, McpUse

_TIMEOUT_SECONDS = 60


class ApiBroker:
    def __init__(self, servers: McpServers, access: McpAccess) -> None:
        self._servers = servers
        self._access = access
        self._vault = access.vault
        self._runs = RevokedRuns(access.vault.path)
        self._effects = AllowedEffects(access.vault.path)

    async def use(self, use: McpUse) -> ForwardResponse:
        self._vault.check_open()
        server = await run_in_threadpool(self._servers.of, use.user, use.connection)
        if server.api is None:
            raise RefusedAddressError
        acts = checked_use(use, server)
        sent = _request(server.api, use)
        await run_in_threadpool(self._runs.check, use.run)
        if acts:
            if use.effect is None:
                raise EffectNotAllowedError
            await run_in_threadpool(self._effects.take, use, use.effect)
        secret = await self._access.current(server, sent.host)
        return await self._send(use, server, sent, secret)

    async def _send(
        self, use: McpUse, server: McpServer, sent: Composed, secret: tuple[UUID, str] | None
    ) -> ForwardResponse:
        key, masks = server.api and server.api.key, tuple[str, ...]()
        # At the last moment, as for any other request
        await run_in_threadpool(self._runs.check, use.run)
        if secret is not None and key is not None:
            sent, masks = with_key(sent, key, secret[1])
            run = use.run.run if use.run else None
            await run_in_threadpool(
                self._vault.record_use, secret[0], connection=use.connection, run=run, host=sent.host
            )
        with no_answer(use.connection):
            http = self._access.http
            async with http.stream(
                sent.method, sent.url, headers=sent.headers, content=sent.body or None, timeout=_TIMEOUT_SECONDS
            ) as answer:
                body = await whole_body(answer)
        if answer.status_code == HTTPStatus.UNAUTHORIZED and secret is not None:
            raise McpRefusedError(McpRefusal.KEY_REFUSED, server.connection)
        return _masked(answer, body, masks)


def _request(api: Api, use: McpUse) -> Composed:
    """RefusedAddressError: it was not picked, or its arguments would make something else of it."""
    operation = next((each for each in api.operations if each.name == use.name), None)
    if operation is None:
        raise RefusedAddressError
    try:
        sent = composed(operation.request, use.arguments, api.routes)
    except BadArgumentsError:
        get_logger().warning("Refused a request to an API", connection=use.connection, tool=use.name)
        raise RefusedAddressError from None
    if sent.host not in api.hosts:
        raise RefusedAddressError
    return sent


def _masked(answer: httpx2.Response, body: bytes, masks: tuple[str, ...]) -> ForwardResponse:
    headers = masked_headers(answer, None)
    # The longest first: one may hold another
    forms = {form for mask in masks for form in (mask, mask.replace("/", "\\/")) if form}
    for each in sorted(forms, key=len, reverse=True):
        body = body.replace(each.encode(), MASK.encode())
        headers = [(name, text.replace(each, MASK)) for name, text in headers]
    return ForwardResponse.model_construct(status=answer.status_code, headers=headers, body=body)
