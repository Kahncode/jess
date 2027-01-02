"""Jess with a key, prices and models picked, the real `secrets` over HTTP, and a fake OpenRouter beyond it."""

import asyncio
import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import override
from uuid import UUID

import uvicorn
from fastapi import FastAPI
from pydantic import HttpUrl
from sqlalchemy import delete, func, select, update

from jess.ai.client import ModelCalls
from jess.commands import Actor, execute
from jess.commands.costs.limits import SetLimit, Target
from jess.commands.models.choosing import AddModel, ListOf, PickModels
from jess.commands.models.prices import read_prices
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.recording import record_secret_events
from jess.db.database import Database
from jess.db.model_models import CostEntry, ModelRest
from jess.settings import SecretsSettings
from jess_secrets.crypto import new_key
from jess_secrets.vault import Vault
from tests.fake_openrouter import KEY, LARGE, SMALL, FakeOpenRouter, picked
from tests.secrets_service import TOKEN, details, service


class _Server(uvicorn.Server):
    """It stops as soon as it is told: uvicorn's own looks every tenth of a second, at the end of every test."""

    def __init__(self, config: uvicorn.Config) -> None:
        super().__init__(config)
        self._told = asyncio.Event()

    @override
    async def main_loop(self) -> None:
        await self._told.wait()

    def stop(self) -> None:
        self.should_exit = True
        self._told.set()


@asynccontextmanager
async def served(vault: Vault, outside: FakeOpenRouter, folder: Path) -> AsyncIterator[SecretsClient]:
    async with served_app(service(vault, outside), folder) as client:
        yield client


@asynccontextmanager
async def served_app(app: FastAPI, folder: Path) -> AsyncIterator[SecretsClient]:
    """Jess's client of a `secrets` on a port of its own: over HTTP, so an answer really arrives in parts."""
    token_file = folder / "secrets_token"
    token_file.write_text(TOKEN, encoding="utf-8")
    listening = socket.create_server(("127.0.0.1", 0))
    # Its connections take it over. asyncio leaves it out for a socket made this way, and each answer waits 40 ms
    listening.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    server = _Server(uvicorn.Config(app, log_config=None, timeout_graceful_shutdown=5))
    serving = asyncio.create_task(server.serve([listening]))
    address = HttpUrl(f"http://127.0.0.1:{listening.getsockname()[1]}")
    client = SecretsClient(SecretsSettings(url=address, token_file=token_file))
    try:
        yield client
    finally:
        await client.close()
        server.stop()
        await asyncio.wait_for(serving, 10)


def reach(client: SecretsClient) -> SecretsSettings:
    """The settings of another client of the same service, such as the worker's."""
    url, token_file = client._client.base_url, client._token_file  # noqa: SLF001 - a test's
    return SecretsSettings(url=HttpUrl(str(url)), token_file=token_file)


@dataclass
class ModelDesk:
    database: Database
    user: UUID
    secrets: SecretsClient
    outside: FakeOpenRouter
    calls: ModelCalls
    key_id: UUID

    async def limit(self, amount: str, **target: UUID | str) -> None:
        command = SetLimit(target=Target.model_validate(target), amount=Decimal(amount))
        async with self.database.transaction(user_id=self.user) as session:
            await execute(session, command, actor=Actor.YOU)

    async def wake(self) -> None:
        """What was at its limit, or down, can be asked again."""
        async with self.database.transaction(user_id=self.user) as session:
            await session.execute(delete(ModelRest))

    async def add(self, model: str, slot: ListOf = "main") -> None:
        """At the end of a list."""
        async with self.database.transaction(user_id=self.user) as session:
            await execute(session, AddModel(slot=slot, model=picked(model)), actor=Actor.YOU)

    async def back(self) -> None:
        """The time each rests until has come."""
        async with self.database.transaction(user_id=self.user) as session:
            await session.execute(update(ModelRest).values(until=func.now() - timedelta(seconds=1)))

    async def entries(self) -> list[CostEntry]:
        async with self.database.transaction(user_id=self.user) as session:
            return list((await session.execute(select(CostEntry).order_by(CostEntry.id))).scalars())


@asynccontextmanager
async def model_desk(database: Database, user: UUID, folder: Path) -> AsyncIterator[ModelDesk]:
    vault, outside = Vault.open(folder / "vault.db", new_key()), FakeOpenRouter()
    key_id = vault.store(user=user, details=details(), value=KEY)
    async with served(vault, outside, folder) as secrets:
        async with database.transaction(user_id=user) as session:
            await record_secret_events(session, secrets)
            await read_prices(session, secrets)
            await execute(session, PickModels(main=picked(LARGE), cheap=picked(SMALL)), actor=Actor.YOU)
        yield ModelDesk(database, user, secrets, outside, ModelCalls(database, secrets), key_id)
