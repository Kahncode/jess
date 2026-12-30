"""
Signing in to a server (tech §5.2), from Jess registered there, or the app you made, to its tokens in the vault.

Starting one gives the service's address, with a state and a PKCE challenge, good once for ten minutes: they live in
memory, so a restart forgets them and the page starts again. What the redirect brings is exchanged where the client was
made, whatever a server says by then.
"""

import hashlib
import secrets
import threading
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from jess_secrets.broker import address_of
from jess_secrets.errors import InvalidValueError
from jess_secrets.mcp import oauth
from jess_secrets.mcp.access import McpAccess
from jess_secrets.mcp.discovery import SignInPlace, find_sign_in
from jess_secrets.mcp.errors import McpRefusedError
from jess_secrets.mcp.oauth import Client, Code, Tokens
from jess_secrets.mcp.servers import McpServers, on_the_web
from shared.mcp_contract import (
    MCP_REDIRECT_PATH,
    AppTyped,
    FinishMcpSignIn,
    McpRefusal,
    McpServer,
    SignedInServer,
    StartedMcpSignIn,
    StartMcpSignIn,
    Way,
)
from shared.secrets_contract import Access, Kind, SecretDetails
from shared.sign_in_contract import AccountRef

VALID_FOR = timedelta(minutes=10)
# More under way at once than one person starts: the oldest goes
_MAX_OPEN = 20
# One that ends sooner and can't be renewed ends before a warning would help
_WORTH_SAYING = timedelta(days=1)


@dataclass(frozen=True)
class NewApp:
    """What a secure field for an app's client ID and secret is for: the one place they may go."""

    account: AccountRef
    place: SignInPlace


@dataclass(frozen=True)
class _Started:
    account: AccountRef
    server: McpServer
    place: SignInPlace
    client_secret_id: UUID
    client: Client = field(repr=False)
    verifier: str = field(repr=False)
    until: datetime
    # How often the connection had been removed: one removed since takes no token
    removals: int


class McpSignIns:
    def __init__(self, servers: McpServers, access: McpAccess, origin: str | None) -> None:
        self._servers = servers
        self._access = access
        self._vault = access.vault
        self._redirect = f"{origin}{MCP_REDIRECT_PATH}" if origin else None
        # By the hash of their state. Only ever touched on the event loop, so taking one out is atomic
        self._started: dict[bytes, _Started] = {}
        self._saving = threading.Lock()
        self._removals: Counter[str] = Counter()

    async def app_field(self, account: AccountRef) -> NewApp:
        server = await run_in_threadpool(self._servers.of, account.user, account.connection)
        return NewApp(account, await find_sign_in(self._access.http, on_the_web(server)))

    def save_app(self, purpose: NewApp, value: str) -> UUID:
        """Save the client ID and secret you typed, in place of the ones there were."""
        try:
            typed = AppTyped.model_validate_json(value)
        except ValidationError:
            # Without its cause, which quotes the value
            raise InvalidValueError from None
        client = Client.at(purpose.place, typed, self._origin(purpose.account.connection), registered=False)
        return self._keep_client(purpose.account, client)

    async def start(self, asked: StartMcpSignIn) -> StartedMcpSignIn:
        account = asked.account
        connection = account.connection
        removals = self._removals[connection]
        server = await run_in_threadpool(self._servers.of, account.user, connection)
        redirect = self._origin(connection)
        try:
            place = await find_sign_in(self._access.http, on_the_web(server))
            secret_id, client = await self._client(account, server, place, redirect)
        except McpRefusedError as error:
            raise error.about(connection) from None
        now, state, verifier = self._access.clock(), secrets.token_urlsafe(32), secrets.token_urlsafe(64)
        kept = [(key, each) for key, each in self._started.items() if each.until > now]
        self._started = dict(kept[-(_MAX_OPEN - 1) :])
        self._started[_hashed(state)] = _Started(
            account, server, place, secret_id, client, verifier, now + VALID_FOR, removals
        )
        address = oauth.sign_in_address(place, client, state=state, verifier=verifier)
        return StartedMcpSignIn(address=address, seconds=int(VALID_FOR.total_seconds()))

    async def finish(self, brought: FinishMcpSignIn) -> SignedInServer:
        """Take what the redirect brought. A state works once, whatever comes with it."""
        started = self._started.pop(_hashed(brought.state), None)
        if started is None or started.until <= self._access.clock():
            raise McpRefusedError(McpRefusal.STATE_REFUSED)
        connection = started.account.connection
        if self._was_removed(started):
            raise McpRefusedError(McpRefusal.STATE_REFUSED)
        try:
            tokens = await self._exchange(started, brought)
            await run_in_threadpool(self._save, started, tokens)
        except McpRefusedError as error:
            if error.refusal is McpRefusal.CLIENT_REFUSED and started.client.registered:
                # The next sign-in registers Jess again
                await run_in_threadpool(self._forget_client, started)
            raise error.about(connection) from None
        return SignedInServer(user=started.account.user, connection=connection)

    def forget(self, user: UUID, connection: str) -> None:
        """Delete all there is of a connection. A sign-in under way for it is refused when it finishes."""
        with self._saving:
            self._removals[connection] += 1
            self._vault.delete_connection(connection, user=user)
            self._servers.forget(user, connection)

    def _was_removed(self, started: _Started) -> bool:
        return self._removals[started.account.connection] != started.removals

    def _origin(self, connection: str) -> str:
        if self._redirect is None:
            raise McpRefusedError(McpRefusal.NO_ADDRESS, connection)
        return self._redirect

    async def _client(
        self, account: AccountRef, server: McpServer, place: SignInPlace, redirect: str
    ) -> tuple[UUID, Client]:
        if await run_in_threadpool(self._has_client, account):
            held_id, held = await run_in_threadpool(self._access.client, account.user, account.connection)
            if held.is_for(place, redirect) and held.registered == (server.way is Way.REGISTRATION):
                return held_id, held
        if server.way is not Way.REGISTRATION:
            raise McpRefusedError(McpRefusal.CLIENT_REFUSED, ways=(server.way,))
        client = await oauth.register(self._access.http, place, redirect)
        return await run_in_threadpool(self._keep_client, account, client), client

    def _has_client(self, account: AccountRef) -> bool:
        return self._vault.find(user=account.user, connection=account.connection, kind=Kind.OAUTH_CLIENT) is not None

    async def _exchange(self, started: _Started, brought: FinishMcpSignIn) -> Tokens:
        place, client = started.place, started.client
        # Another service's answer, to have the code sent to the wrong one (RFC 9207)
        if brought.iss != place.issuer and (brought.iss is not None or place.names_itself):
            raise McpRefusedError(McpRefusal.SIGN_IN_REFUSED)
        if not brought.code:
            raise McpRefusedError(oauth.refusal_of(brought.error or ""))
        _, host = address_of(client.token)
        connection = started.account.connection
        await run_in_threadpool(
            self._vault.record_use, started.client_secret_id, connection=connection, run=None, host=host
        )
        code = Code(brought.code, started.verifier)
        return await oauth.exchange(self._access.http, client, code, place.resource, self._access.clock())

    def _keep_client(self, account: AccountRef, client: Client) -> UUID:
        _, host = address_of(client.token)
        purpose = "To sign in to this service"
        return self._keep(
            account, Kind.OAUTH_CLIENT, client.model_dump_json(), hosts=[host], purpose=purpose, ends=None
        )

    def _save(self, started: _Started, tokens: Tokens) -> None:
        with self._saving:
            # Removed while the service exchanged the code
            if self._was_removed(started):
                raise McpRefusedError(McpRefusal.STATE_REFUSED)
            hosts = [address_of(each)[1] for each in (on_the_web(started.server), started.client.token)]
            ends = tokens.expires_at if tokens.refresh_token is None else None
            told = ends if ends is not None and ends - self._access.clock() >= _WORTH_SAYING else None
            purpose = "To use this service's tools"
            value = tokens.model_dump_json()
            self._keep(started.account, Kind.OAUTH_TOKEN, value, hosts=sorted(set(hosts)), purpose=purpose, ends=told)

    def _keep(  # noqa: PLR0913 - what the vault holds of one
        self, account: AccountRef, kind: Kind, value: str, *, hosts: list[str], purpose: str, ends: datetime | None
    ) -> UUID:
        held = self._vault.find(user=account.user, connection=account.connection, kind=kind)
        if held is not None:
            access = Access(scopes=[], allowed_hosts=hosts, purpose=purpose)
            self._vault.replace(held, value, user=account.user, expires_at=ends, access=access)
            return held
        client = kind is Kind.OAUTH_CLIENT
        details = SecretDetails(
            name=f"{account.label}, app" if client else account.label,
            purpose=purpose,
            kind=kind,
            connection=account.connection,
            standalone=False,
            space_id=account.space_id,
            allowed_hosts=hosts,
            expires_at=ends,
            get_again="Sign in again to this service",
        )
        return self._vault.store(user=account.user, details=details, value=value)

    def _forget_client(self, started: _Started) -> None:
        self._vault.delete(started.client_secret_id, user=started.account.user)


def _hashed(state: str) -> bytes:
    return hashlib.sha256(state.encode()).digest()
