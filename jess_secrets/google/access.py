"""
Access tokens (tech §1.5): what a request carries, made from the sign-in's refresh token and kept in memory alone.

One is refreshed a few minutes before it ends, once however many requests wait for it. A refresh that Google refuses
deletes nothing: the refresh token stays in the vault, and the request fails saying why.
"""

import asyncio
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

import httpx2
from pydantic import AwareDatetime, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from jess_secrets.errors import WrongConnectionError
from jess_secrets.google import oauth
from jess_secrets.google.oauth import Access, SignInError
from jess_secrets.vault import Vault
from shared.secrets_contract import Data, Kind
from shared.sign_in_contract import AccountId, OAuthClient, Permission, SignInRefusal

_BEFORE_IT_ENDS = timedelta(minutes=5)


class SignIn(Data):
    """A sign-in, as the value of its secret (`Kind.OAUTH_TOKEN`), in JSON."""

    # The app it was made with: another one can't refresh it
    client_id: str
    refresh_token: Annotated[str, Field(repr=False)]
    account_id: AccountId
    granted: list[Permission]
    # Google granted a permission that sends mail, asked for or not
    lets_send: bool = False
    # All that Google ever granted this connection, in its own names: adding to a sign-in brings all of it back
    ever_granted: frozenset[str] = frozenset()
    expires_at: AwareDatetime | None

    @classmethod
    def of(cls, value: str) -> SignIn:
        try:
            return cls.model_validate_json(value)
        except ValidationError:
            # Another kind of secret. Without its cause, which quotes the value
            raise WrongConnectionError from None


@dataclass(frozen=True)
class _Kept:
    # A new sign-in has another one: what was kept for the old is never used for it
    refresh_token: str = field(repr=False)
    token: str = field(repr=False)
    until: datetime


class AccessTokens:
    def __init__(
        self, vault: Vault, http: httpx2.AsyncClient, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._vault = vault
        self.http = http
        self.clock = clock
        self._kept: dict[UUID, _Kept] = {}
        self._refreshing: defaultdict[UUID, asyncio.Lock] = defaultdict(asyncio.Lock)

    def keep(self, secret_id: UUID, refresh_token: str, access: Access) -> None:
        until = self.clock() + timedelta(seconds=access.seconds) - _BEFORE_IT_ENDS
        self._kept[secret_id] = _Kept(refresh_token, access.token, until)

    def drop(self, secret_id: UUID) -> None:
        """Its sign-in was deleted: so is what was made from it."""
        self._kept.pop(secret_id, None)

    def forget(self, secret_id: UUID, token: str) -> None:
        """Google refused this one before its time: the next request asks for another."""
        if (kept := self._kept.get(secret_id)) is not None and kept.token == token:
            del self._kept[secret_id]

    async def current(self, secret_id: UUID, value: str, *, user: UUID, connection: str) -> str:
        """An access token that is still good, for the sign-in whose secret has this value."""
        sign_in = SignIn.of(value)
        async with self._refreshing[secret_id]:
            kept = self._kept.get(secret_id)
            if kept is None or kept.refresh_token != sign_in.refresh_token or kept.until <= self.clock():
                access = await self._refresh(secret_id, sign_in, user, connection)
                self.keep(secret_id, sign_in.refresh_token, access)
                return access.token
            return kept.token

    async def _refresh(self, secret_id: UUID, sign_in: SignIn, user: UUID, connection: str) -> Access:
        client_id, client = await run_in_threadpool(read_client, self._vault, user, connection)
        if client.client_id != sign_in.client_id:
            raise SignInError(SignInRefusal.ENDED, connection)
        for used in (client_id, secret_id):
            await run_in_threadpool(
                self._vault.record_use, used, connection=connection, run=None, host=oauth.TOKEN_HOST
            )
        try:
            return await oauth.refresh(self.http, client, sign_in.refresh_token)
        except SignInError as error:
            raise SignInError(error.refusal, connection) from None


def read_client(vault: Vault, user: UUID, connection: str) -> tuple[UUID, OAuthClient]:
    """The connection's client ID and secret, with their secret's id."""
    client_id = vault.find(user=user, connection=connection, kind=Kind.OAUTH_CLIENT)
    if client_id is None:
        raise SignInError(SignInRefusal.CLIENT_REFUSED, connection)
    value = vault.use(client_id, user=user, connection=connection).value
    return client_id, OAuthClient.model_validate_json(value)
