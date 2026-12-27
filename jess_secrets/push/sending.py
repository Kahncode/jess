"""
Sending a notification to one device (tech §3.12): the only thing `jess` can have posted to a push service.

The address must be a browser's push service's (`shared.push_contract.push_address`), and no redirect is followed. An
address and its keys let whoever has them reach the device, so a log names the host alone.
"""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from http import HTTPStatus
from uuid import UUID

import httpx2
from fastapi import FastAPI
from starlette.concurrency import run_in_threadpool

from jess_secrets.errors import RefusedAddressError
from jess_secrets.push.encryption import ENCODING, encrypt
from jess_secrets.push.key import VapidKey, new_value
from jess_secrets.vault import Vault
from shared.core.logging import get_logger
from shared.push_contract import PushKey, PushResult, PushSent, SendPush, push_address

_TIMEOUT_SECONDS = 10
# Four weeks: the longest the push services keep one
_LONGEST_SECONDS = 28 * 24 * 3600
_GONE = (HTTPStatus.NOT_FOUND, HTTPStatus.GONE)
_LATER = (HTTPStatus.REQUEST_TIMEOUT, HTTPStatus.TOO_MANY_REQUESTS)


class Pushes:
    def __init__(
        self, vault: Vault, client: httpx2.AsyncClient, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._vault = vault
        self._client = client
        self._clock = clock

    async def key(self, user: UUID) -> VapidKey:
        """The user's, made now if there is none. Never answered: only its public half is."""
        return VapidKey(await run_in_threadpool(self._vault.push_key, user, new_value))

    async def send(self, asked: SendPush) -> PushResult:
        url = push_address(asked.subscription.endpoint)
        if url is None:
            get_logger().warning("Refused to send a notification: not a known push service")
            raise RefusedAddressError
        key, now = await self.key(asked.user), self._clock()
        if key.public != asked.subscription.key:
            return PushResult.GONE
        seconds = int((asked.until - now).total_seconds())
        if seconds <= 0:
            return PushResult.LATE
        headers = {
            "Authorization": key.authorization(f"https://{url.host}", now),
            "Content-Encoding": ENCODING,
            "Content-Type": "application/octet-stream",
            "TTL": str(min(seconds, _LONGEST_SECONDS)),
            # Shown at once, also on a phone that sleeps
            "Urgency": "high",
        }
        return await self._post(url, headers, encrypt(asked.payload.encode(), asked.subscription))

    async def _post(self, url: httpx2.URL, headers: dict[str, str], body: bytes) -> PushResult:
        try:
            async with (
                asyncio.timeout(_TIMEOUT_SECONDS),
                self._client.stream("POST", url, headers=headers, content=body, follow_redirects=False) as response,
            ):
                status = response.status_code
        except (httpx2.HTTPError, TimeoutError) as error:
            get_logger().warning("A push service didn't answer", host=url.host, error=type(error).__name__)
            return PushResult.LATER
        if response.is_success:
            return PushResult.SENT
        get_logger().warning("A push service didn't take a notification", host=url.host, status=status)
        if status in _GONE:
            return PushResult.GONE
        return PushResult.LATER if status in _LATER or response.is_server_error else PushResult.REFUSED


def add_push(app: FastAPI, pushes: Pushes) -> None:
    @app.get("/push/key")
    async def key(user: UUID) -> PushKey:
        return PushKey(key=(await pushes.key(user)).public)

    @app.post("/push")
    async def send(body: SendPush) -> PushSent:
        """Encrypt it for this device and post it. What became of it; the push service's own words stay here."""
        return PushSent(result=await pushes.send(body))
