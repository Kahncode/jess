"""Jess's API with the real `secrets` service, and an invented heartbeat service and bucket outside, for the tests."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient, Response

from jess.api.main import create_app
from jess.api.sessions import SESSION_COOKIE
from jess.commands.secrets.client import SecretsClient
from jess.db.database import Database
from jess.settings import JessSettings
from jess.worker.heartbeat import heartbeat_pass
from jess.worker.tick import record_tick
from jess_secrets.crypto import new_key
from jess_secrets.vault import Vault
from shared.heartbeat_contract import Heartbeat
from tests.conftest import ADDRESS, signed_in_token, write_headers
from tests.fake_bucket import BUCKET, FakeBucket
from tests.secrets_service import client_of, service

HOST = "ping.example.com"
ALIVE, BACKUPS = "alive-4f1d", "backups-9c2e"
ADDRESSES = Heartbeat(alive=f"https://{HOST}/{ALIVE}", backups=f"https://{HOST}/{BACKUPS}")
STALE_AFTER = 60


@dataclass
class Outside:
    """The bucket, and a service with a check per address: what it was sent, and what it answers instead."""

    bucket: FakeBucket = field(default_factory=FakeBucket)
    pings: list[str] = field(default_factory=list)
    answers: dict[str, Callable[[], Response]] = field(default_factory=dict)

    def __call__(self, request: httpx2.Request) -> Response:
        if request.url.host == BUCKET.address:
            return self.bucket(request)
        assert (request.method, request.url.host) == ("GET", HOST)
        check = request.url.path.removeprefix("/")
        self.pings.append(check)
        return self.answers.get(check, lambda: Response(200, text="OK"))()


@dataclass
class Jess:
    app: FastAPI
    api: AsyncClient
    database: Database
    user: UUID
    folder: Path
    outside: Outside = field(default_factory=Outside)

    def start_secrets(self, name: str, key: bytes) -> Vault:
        folder = self.folder / name
        for each in (folder, self.folder / "backups", self.folder / "backups" / "vault"):
            each.mkdir(exist_ok=True)
        self.vault = Vault.open(folder / "vault.db", key)
        self.secrets = service(self.vault, self.outside, self.folder / "backups")
        self.app.state.secrets = client_of(self.secrets, self.folder)
        return self.vault

    @property
    def client(self) -> SecretsClient:
        return self.app.state.secrets

    async def set_up(self, backups: str = ADDRESSES.backups) -> Response:
        body = {"alive": ADDRESSES.alive, "backups": backups}
        return await self.api.put("/api/backups/heartbeat", headers=write_headers(), json=body)

    async def activity(self) -> list[str]:
        return [entry["summary"] for entry in (await self.api.get("/api/activity")).json()["entries"]]

    async def heartbeat(self) -> dict[str, Any] | None:
        return (await self.api.get("/api/backups")).json()["heartbeat"]

    async def beat(self, client: SecretsClient | None = None) -> None:
        await heartbeat_pass(self.database, client or self.client, STALE_AFTER)


@asynccontextmanager
async def heartbeat_jess(
    settings: JessSettings, database: Database, user_id: UUID, folder: Path
) -> AsyncIterator[Jess]:
    async with database.transaction(user_id=user_id) as session:
        token = await signed_in_token(session)
    await record_tick(database)
    app = create_app(settings)
    await app.state.secrets.close()
    async with AsyncClient(transport=ASGITransport(app), base_url=ADDRESS, cookies={SESSION_COOKIE: token}) as client:
        jess = Jess(app, client, database, user_id, folder)
        jess.start_secrets("vault é", new_key())
        yield jess
    await app.state.secrets.close()
    await app.state.database.close()
