"""
The outside heartbeat (tech §1.15, D63): the pings that tell a service of yours that Jess runs and backups go on.

The two addresses are one secret, tested with a ping to each before it is saved. Pings leave from here alone, to the
addresses' own hosts, and each use is written down before it. When each sign last arrived is kept in a small SQLite file
beside the vault, which holds nothing secret: without it, the next sign writes it again.
"""

import asyncio
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import httpx2
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from jess_secrets.broker import address_of
from jess_secrets.errors import InvalidValueError, NoAnswerError, RefusedAddressError, SecretNotFoundError, VaultError
from jess_secrets.vault import Vault
from shared.core.logging import get_logger
from shared.heartbeat_contract import Heartbeat, HeartbeatTest, HeartbeatView, PingProblem, Sign
from shared.secrets_contract import Kind, SecretDetails

CONNECTION = "heartbeat"
_TIMEOUT_SECONDS = 10
_MAX_ANSWER_BYTES = 1000
_SCHEMA = "CREATE TABLE IF NOT EXISTS signs (sign TEXT PRIMARY KEY, at TEXT NOT NULL)"


class HeartbeatRefusedError(VaultError):
    """A test ping didn't arrive: nothing was saved."""

    def __init__(self, test: HeartbeatTest) -> None:
        super().__init__("a test ping didn't arrive")
        self.test = test


@dataclass(frozen=True)
class _Address:
    url: httpx2.URL = field(repr=False)
    host: str


type _Addresses = dict[Sign, _Address]


class Heartbeats:
    def __init__(
        self, vault: Vault, client: httpx2.AsyncClient, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._vault = vault
        self._client = client
        self._clock = clock
        self._signs = _Signs(vault.path.with_name("heartbeat.db"))

    async def send(self, user: UUID, sign: Sign) -> None:
        """Send one sign. SecretNotFoundError: no heartbeat is set up. NoAnswerError: it didn't arrive."""
        secret_id, addresses = await run_in_threadpool(self._read, user)
        address = addresses[sign]
        await run_in_threadpool(self._vault.record_use, secret_id, connection=CONNECTION, run=None, host=address.host)
        if (problem := await self._ping(address)) is not None:
            get_logger().warning("A sign didn't reach the heartbeat service", sign=sign, problem=problem)
            raise NoAnswerError
        await run_in_threadpool(self._signs.arrived, self._clock(), sign)

    async def after_copy(self, user: UUID) -> None:
        """The backups reached the bucket. A sign that fails changes nothing of the copy: the service then says so."""
        try:
            await self.send(user, Sign.BACKUPS)
        except SecretNotFoundError, NoAnswerError:
            return  # none is set up, or logged already
        except Exception as error:  # noqa: BLE001 - whatever stopped it, the copy worked
            get_logger().error("The backups' sign was not sent", error=type(error).__name__)

    async def view(self, user: UUID) -> HeartbeatView:
        secret_id, _ = await run_in_threadpool(self._read, user)
        at = await run_in_threadpool(self._signs.read)
        return HeartbeatView(secret_id=secret_id, alive_at=at.get(Sign.ALIVE), backups_at=at.get(Sign.BACKUPS))

    async def save(self, user: UUID, value: str, lost_id: UUID | None = None) -> UUID:
        """
        Ping both addresses typed into a secure field, then save them in place of those there were. Their secret's id.

        `lost_id`: the one they had in a vault that was lost, used again when this vault holds none.
        """
        addresses = _parsed(value)
        test = await self._test(addresses)
        if not test.passed:
            raise HeartbeatRefusedError(test)
        secret_id = await run_in_threadpool(self._save, user, value, addresses, lost_id)
        await run_in_threadpool(self._signs.arrived, self._clock(), *Sign)
        return secret_id

    async def _test(self, addresses: _Addresses) -> HeartbeatTest:
        alive, backups = addresses[Sign.ALIVE], addresses[Sign.BACKUPS]
        if alive.url == backups.url:
            return HeartbeatTest(alive=await self._ping(alive), backups=PingProblem.SAME)
        first, second = await asyncio.gather(self._ping(alive), self._ping(backups))
        return HeartbeatTest(alive=first, backups=second)

    async def _ping(self, address: _Address) -> PingProblem | None:
        """One request. Its address is the secret, so neither it nor an error's words are ever logged."""
        try:
            async with (
                asyncio.timeout(_TIMEOUT_SECONDS),
                self._client.stream("GET", address.url) as response,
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

    def _read(self, user: UUID) -> tuple[UUID, _Addresses]:
        ids = self._vault.ids(user, Kind.HEARTBEAT_URL)
        if not ids:
            raise SecretNotFoundError
        secret = self._vault.use(ids[-1], user=user, connection=CONNECTION)
        addresses = _parsed(secret.value)
        if not _hosts(addresses) <= secret.allowed_hosts:
            raise RefusedAddressError
        return ids[-1], addresses

    def _save(self, user: UUID, value: str, addresses: _Addresses, lost_id: UUID | None) -> UUID:
        hosts = _hosts(addresses)
        ids = self._vault.ids(user, Kind.HEARTBEAT_URL)
        if not ids:
            return self._vault.store(user=user, details=_details(hosts), value=value, secret_id=lost_id)
        if self._vault.use(ids[-1], user=user, connection=CONNECTION).allowed_hosts == hosts:
            self._vault.replace(ids[-1], value, user=user)
            return ids[-1]
        # Another service: a secret's hosts never change
        return self._vault.store(user=user, details=_details(hosts), value=value, instead_of=ids[-1])


class _Signs:
    """When each sign last arrived."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def read(self) -> dict[Sign, datetime]:
        if not self._path.exists():
            return {}
        try:
            with closing(sqlite3.connect(self._path, timeout=5)) as db:
                return {Sign(sign): datetime.fromisoformat(at) for sign, at in db.execute("SELECT * FROM signs")}
        except sqlite3.DatabaseError:
            return {}

    def arrived(self, at: datetime, *signs: Sign) -> None:
        """Write it down. A damaged file starts again."""
        try:
            self._write(at, signs)
        except sqlite3.OperationalError:
            raise
        except sqlite3.DatabaseError:
            self._path.unlink(missing_ok=True)
            self._write(at, signs)

    def _write(self, at: datetime, signs: tuple[Sign, ...]) -> None:
        with closing(sqlite3.connect(self._path, timeout=5)) as db, db:
            db.execute(_SCHEMA)
            db.executemany("INSERT OR REPLACE INTO signs VALUES (?, ?)", [(sign, at.isoformat()) for sign in signs])


def _parsed(value: str) -> _Addresses:
    """Both addresses, each HTTPS at a host a secret may go to."""
    try:
        given = Heartbeat.model_validate_json(value)
        addresses = {
            Sign.ALIVE: _Address(*address_of(given.alive)),
            Sign.BACKUPS: _Address(*address_of(given.backups)),
        }
        _details(_hosts(addresses))
    except ValidationError, RefusedAddressError:
        # Without its cause, which quotes the value
        raise InvalidValueError from None
    return addresses


def _hosts(addresses: _Addresses) -> frozenset[str]:
    return frozenset(address.host for address in addresses.values())


def _details(hosts: frozenset[str]) -> SecretDetails:
    return SecretDetails(
        name="Heartbeat addresses",
        purpose="So you hear when I am down",
        kind=Kind.HEARTBEAT_URL,
        connection=CONNECTION,
        standalone=True,
        allowed_hosts=sorted(hosts),
        get_again="Your heartbeat service, the ping address of each of the two checks",
    )
