"""
What a request to a server carries: its key, or an access token made from its sign-in.

A token is renewed a few minutes before it ends, once however many requests wait for it. Where the service gives a new
refresh token with it, that one is in the vault before the token is used: the old one no longer works.
"""

import asyncio
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx2
from starlette.concurrency import run_in_threadpool

from jess_secrets.broker import address_of
from jess_secrets.errors import RefusedAddressError
from jess_secrets.mcp import oauth
from jess_secrets.mcp.errors import McpRefusedError
from jess_secrets.mcp.oauth import Client, Tokens
from jess_secrets.vault import Vault
from shared.mcp_contract import McpRefusal, McpServer, Way
from shared.secrets_contract import Kind

_BEFORE_IT_ENDS = timedelta(minutes=5)


class McpAccess:
    def __init__(
        self, vault: Vault, http: httpx2.AsyncClient, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self.vault = vault
        self.http = http
        self.clock = clock
        self._renewing: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def current(self, server: McpServer, host: str, *, refused: str | None = None) -> tuple[UUID, str] | None:
        """
        The secret to send to this host, and its id; None for a server that lets anyone in.

        `refused`: the one the server just refused, for another in its place.
        """
        if server.way is Way.OPEN:
            return None
        if server.way is Way.KEY:
            return await run_in_threadpool(self._key, server, host)
        async with self._renewing[server.connection]:
            secret_id, held = await run_in_threadpool(self._tokens, server, host)
            now = self.clock()
            ending = held.expires_at is not None and held.expires_at - _BEFORE_IT_ENDS <= now
            if held.access_token != refused and (not ending or (held.refresh_token is None and _good(held, now))):
                return secret_id, held.access_token
            return secret_id, (await self._renew(server, secret_id, held)).access_token

    async def _renew(self, server: McpServer, secret_id: UUID, held: Tokens) -> Tokens:
        try:
            client_id, client = await run_in_threadpool(self.client, server.user, server.connection)
            _, host = address_of(client.token)
            for used in (client_id, secret_id):
                await run_in_threadpool(self.vault.record_use, used, connection=server.connection, run=None, host=host)
            new = await oauth.refresh(self.http, client, held, self.clock())
        except McpRefusedError as error:
            raise error.about(server.connection) from None
        await run_in_threadpool(self.vault.replace, secret_id, new.model_dump_json(), user=server.user, told=False)
        return new

    def client(self, user: UUID, connection: str) -> tuple[UUID, Client]:
        found = self.vault.find(user=user, connection=connection, kind=Kind.OAUTH_CLIENT)
        if found is None:
            raise McpRefusedError(McpRefusal.CLIENT_REFUSED, connection)
        value = self.vault.use(found, user=user, connection=connection).value
        return found, Client.model_validate_json(value)

    def _key(self, server: McpServer, host: str) -> tuple[UUID, str]:
        return self._held(server, host, Kind.API_KEY)

    def _tokens(self, server: McpServer, host: str) -> tuple[UUID, Tokens]:
        secret_id, value = self._held(server, host, Kind.OAUTH_TOKEN)
        return secret_id, Tokens.model_validate_json(value)

    def _held(self, server: McpServer, host: str, kind: Kind) -> tuple[UUID, str]:
        found = self.vault.find(user=server.user, connection=server.connection, kind=kind)
        if found is None:
            raise McpRefusedError(McpRefusal.NOT_SIGNED_IN, server.connection)
        secret = self.vault.use(found, user=server.user, connection=server.connection)
        if host not in secret.allowed_hosts:
            raise RefusedAddressError
        if not secret.value.isascii() or not secret.value.isprintable():
            raise McpRefusedError(McpRefusal.KEY_REFUSED, server.connection)
        return found, secret.value


def _good(held: Tokens, now: datetime) -> bool:
    return held.expires_at is None or held.expires_at > now
