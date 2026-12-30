"""
The outside heartbeat (tech §1.15, D63, D82): the pings that tell a service of yours that Jess runs and backups go on.

Its two addresses are settings, not secrets: they are in a plain file beside the vault, with when each sign last arrived,
and each is tested with a ping before they are saved. Pings leave from here alone, to those addresses: whoever asks for
one never says where it goes.
"""

import asyncio
import os
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx2
from fastapi import FastAPI, status
from pydantic import AwareDatetime, TypeAdapter, ValidationError
from starlette.concurrency import run_in_threadpool

from jess_secrets.broker import address_of
from jess_secrets.errors import InvalidValueError, NoAnswerError, RefusedAddressError, VaultError
from jess_secrets.vault import Vault
from shared.core.logging import get_logger
from shared.heartbeat_contract import Heartbeat, HeartbeatTest, HeartbeatView, PingProblem, Sign
from shared.secrets_contract import Data, Host

# Beside the vault, and the name its nightly copies are made from (`shared.backups.nightly_file`)
FILE = "heartbeat.json"
_TIMEOUT_SECONDS = 10
_MAX_ANSWER_BYTES = 1000
_HOST: TypeAdapter[str] = TypeAdapter(Host)


class HeartbeatRefusedError(VaultError):
    """A test ping didn't arrive: nothing was saved."""

    def __init__(self, test: HeartbeatTest) -> None:
        super().__init__("a test ping didn't arrive")
        self.test = test


class _Kept(Data):
    """What the file holds."""

    addresses: Heartbeat
    arrived: dict[Sign, AwareDatetime]


type _Urls = dict[Sign, httpx2.URL]


class Heartbeats:
    def __init__(
        self, vault: Vault, client: httpx2.AsyncClient, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._vault = vault
        self._client = client
        self._clock = clock
        self._file = _File(vault.path.with_name(FILE))

    async def send(self, sign: Sign) -> None:
        """Send one sign, if a heartbeat is set up. NoAnswerError: it didn't arrive."""
        # "Jess is running" also says that the vault opens
        self._vault.check_open()
        kept = await run_in_threadpool(self._file.read)
        if kept is None:
            return
        if (problem := await self._ping(_urls(kept.addresses)[sign])) is not None:
            get_logger().warning("A sign didn't reach the heartbeat service", sign=sign, problem=problem)
            raise NoAnswerError
        await run_in_threadpool(self._file.arrived, sign, self._clock())

    async def after_copy(self) -> None:
        """The backups reached the bucket. A sign that fails changes nothing of the copy: the service then says so."""
        try:
            await self.send(Sign.BACKUPS)
        except NoAnswerError:
            return  # logged already
        except Exception as error:  # noqa: BLE001 - whatever stopped it, the copy worked
            get_logger().error("The backups' sign was not sent", error=type(error).__name__)

    async def view(self) -> HeartbeatView | None:
        """None: none is set up."""
        self._vault.check_open()
        kept = await run_in_threadpool(self._file.read)
        if kept is None:
            return None
        at = kept.arrived
        return HeartbeatView(addresses=kept.addresses, alive_at=at.get(Sign.ALIVE), backups_at=at.get(Sign.BACKUPS))

    async def save(self, addresses: Heartbeat) -> None:
        """Ping both addresses, then save them in place of those there were."""
        self._vault.check_open()
        test = await self._test(_urls(addresses))
        if not test.passed:
            raise HeartbeatRefusedError(test)
        await run_in_threadpool(
            self._file.write, _Kept(addresses=addresses, arrived=dict.fromkeys(Sign, self._clock()))
        )

    async def _test(self, urls: _Urls) -> HeartbeatTest:
        alive, backups = urls[Sign.ALIVE], urls[Sign.BACKUPS]
        if alive == backups:
            return HeartbeatTest(alive=await self._ping(alive), backups=PingProblem.SAME)
        first, second = await asyncio.gather(self._ping(alive), self._ping(backups))
        return HeartbeatTest(alive=first, backups=second)

    async def _ping(self, url: httpx2.URL) -> PingProblem | None:
        """One request. Whoever has its address can ping in Jess's place, so neither it nor an error's words are logged."""
        try:
            async with (
                asyncio.timeout(_TIMEOUT_SECONDS),
                self._client.stream("GET", url) as response,
            ):
                said = b""
                async for chunk in response.aiter_bytes():
                    said += chunk
                    if len(said) >= _MAX_ANSWER_BYTES:
                        break
        except httpx2.HTTPError, TimeoutError:
            return PingProblem.NO_ANSWER
        if response.is_success:
            # healthchecks.io answers 200 for a check it doesn't have, and says so in the body
            return PingProblem.NO_CHECK if b"not found" in said[:_MAX_ANSWER_BYTES].lower() else None
        return PingProblem.NO_CHECK if response.is_client_error else PingProblem.NO_ANSWER


class _File:
    """The addresses and when each sign last arrived. It is written aside and takes its place whole."""

    def __init__(self, path: Path) -> None:
        self._path = path
        # The two signs may arrive at once, each in a thread of its own
        self._lock = threading.Lock()

    def read(self) -> _Kept | None:
        """None: none is set up, or the file is damaged, and the addresses are to type again."""
        try:
            return _Kept.model_validate_json(self._path.read_bytes())
        except FileNotFoundError:
            return None
        except ValidationError:
            get_logger().error("The heartbeat's file is damaged, so no sign is sent")
            return None

    def write(self, kept: _Kept) -> None:
        with self._lock:
            self._replace(kept)

    def arrived(self, sign: Sign, at: datetime) -> None:
        with self._lock:
            if (kept := self.read()) is not None:
                self._replace(kept.model_copy(update={"arrived": {**kept.arrived, sign: at}}))

    def _replace(self, kept: _Kept) -> None:
        writing = self._path.with_name(f".{self._path.name}.writing")
        fd = os.open(writing, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as file:
            file.write(kept.model_dump_json().encode())
            file.flush()
            os.fsync(file.fileno())
        writing.replace(self._path)


def _urls(given: Heartbeat) -> _Urls:
    """Both addresses, each HTTPS at a host."""
    try:
        urls = {Sign.ALIVE: address_of(given.alive), Sign.BACKUPS: address_of(given.backups)}
        for _, host in urls.values():
            _HOST.validate_python(host)
    except ValidationError, RefusedAddressError:
        raise InvalidValueError from None
    return {sign: url for sign, (url, _) in urls.items()}


def add_heartbeat(app: FastAPI, heartbeats: Heartbeats) -> None:
    @app.get("/heartbeat")
    async def heartbeat() -> HeartbeatView | None:
        """Where each sign goes and when it last arrived. None: none is set up."""
        return await heartbeats.view()

    @app.put("/heartbeat", status_code=status.HTTP_204_NO_CONTENT)
    async def set_up(body: Heartbeat) -> None:
        """Save the two addresses, once a test ping reached each."""
        await heartbeats.save(body)

    @app.post("/heartbeat/alive", status_code=status.HTTP_204_NO_CONTENT)
    async def alive() -> None:
        """
        The worker's checks pass: say that Jess is running, at the address kept here.

        It takes nothing, so no caller chooses where the ping goes. The other sign is sent by the copy alone.
        """
        await heartbeats.send(Sign.ALIVE)
