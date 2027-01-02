"""One call to the `secrets` container, with its service credential (`jess.commands.secrets.client`)."""

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

import httpx2

from jess.commands.secrets.refusals import (
    AddressNotAllowedError,
    EffectNotAllowedError,
    NotSentError,
    SecretNotFoundError,
    SecretsLostError,
    SecretsUnavailableError,
    ServerRefusedError,
    SignInFailedError,
    VaultCannotOpenError,
    WrongConnectionError,
    refusal,
)
from jess.commands.secrets.streaming import OpenedStream, opened
from jess.db.fencing import RunStoppedError
from jess.settings import SecretsSettings
from shared.core.logging import forward_request_id
from shared.effect_contract import Claim

# An idle connection is let go before `secrets` closes it, after 5 seconds (uvicorn's own): a request sent on one just as it
# is closed fails, and may not be sent again
_CONNECTIONS = httpx2.Limits(max_connections=100, max_keepalive_connections=20, keepalive_expiry=2)
_TIMEOUT_SECONDS = 10


# Refused before anything left
_NEVER_LEFT = (
    AddressNotAllowedError,
    EffectNotAllowedError,
    NotSentError,
    RunStoppedError,
    SecretNotFoundError,
    ServerRefusedError,
    SignInFailedError,
    VaultCannotOpenError,
    WrongConnectionError,
)


@dataclass
class Sent:
    """Whether a write of an effect may have reached its service: then only its answer tells that it wasn't made."""

    maybe: bool = False

    @contextmanager
    def trying(self) -> Iterator[None]:
        before, self.maybe = self.maybe, True
        try:
            yield
        except _NEVER_LEFT:
            self.maybe = before
            raise


class SecretsCalls:
    # The effect each write is for, and whether one may have been made
    _effect: Claim | None
    _sent: Sent

    def __init__(self, settings: SecretsSettings, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self._token_file = settings.token_file
        self._client = httpx2.AsyncClient(
            base_url=str(settings.url or ""),
            trust_env=False,
            transport=transport,
            limits=_CONNECTIONS,
            event_hooks={"request": [forward_request_id]},
        )

    @property
    def acting(self) -> bool:
        """It is one effect's (`for_effect`)."""
        return self._effect is not None

    @property
    def effect(self) -> Claim:
        """The effect it is for, as `secrets` is told of it."""
        assert self._effect is not None  # noqa: S101 - whoever asks is making one
        return self._effect

    def may_have_acted(self) -> None:
        """Before what may make an effect elsewhere than through `secrets`: only its own answer tells then that it didn't."""
        self._sent.maybe = True

    async def close(self) -> None:
        await self._client.aclose()

    async def _call(
        self,
        method: str,
        path: str,
        *,
        body: str | bytes | None = None,
        media_type: str = "application/json",
        wait: float = _TIMEOUT_SECONDS,
    ) -> bytes:
        headers = await self._headers(media_type)
        try:
            response = await self._client.request(method, path, content=body, headers=headers, timeout=wait)
        except httpx2.RequestError:
            raise SecretsUnavailableError from None
        if response.is_success:
            return response.content
        raise refusal(response)

    async def _open(self, path: str, body: str, wait: float) -> OpenedStream:
        """
        The answer as it arrives. Close it, whatever becomes of it: that ends the request.

        SecretsLostError, or NoAnswerError but not NotSentError: the service may have got the request all the same.
        """
        headers = await self._headers("application/json")
        sent = self._client.build_request("POST", path, content=body, headers=headers, timeout=wait)
        try:
            return await opened(await self._client.send(sent, stream=True))
        except httpx2.ConnectError, httpx2.ConnectTimeout, httpx2.PoolTimeout:
            raise SecretsUnavailableError from None
        except httpx2.RequestError:
            raise SecretsLostError from None

    async def _headers(self, media_type: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {await asyncio.to_thread(self._token)}", "Content-Type": media_type}

    def _token(self) -> str:
        """The service credential; without it, or the service's address, there is no vault to call."""
        if self._token_file is None or not self._client.base_url.host:
            raise SecretsUnavailableError
        try:
            return self._token_file.read_text(encoding="utf-8").strip()
        except OSError:
            raise SecretsUnavailableError from None
