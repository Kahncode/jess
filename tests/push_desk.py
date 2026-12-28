"""Jess's API with the real `secrets` service and a fake push service outside, for the tests of notifications."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.api.main import create_app
from jess.api.sessions import SESSION_COOKIE
from jess.commands import Actor, execute
from jess.commands.push.devices import AddPushDevice, push_devices
from jess.commands.push.sending import Notification, deliver, notify_device
from jess.commands.secrets.client import SecretsClient
from jess.db.database import Database
from jess.db.notification_models import AppNotice
from jess.db.user import require_user
from jess.jobs import Work
from jess.settings import JessSettings
from jess_secrets.crypto import new_key
from jess_secrets.vault import Vault
from tests.conftest import ADDRESS, signed_in_token, write_headers
from tests.fake_push import Device, FakePush
from tests.secrets_service import client_of, service

DENTIST = Notification(title="Jess", body="Dentist at 15:00 é", opens="/tasks/1")


async def fill_push(session: AsyncSession) -> None:
    """A device, and a notification on its way there."""
    command = await AddPushDevice.example(session)
    device = await execute(session, command, actor=Actor.YOU)
    shown = {"title": DENTIST.title, "body": DENTIST.body, "opens": DENTIST.opens}
    session.add(AppNotice(id=uuid7(), user_id=await require_user(session), session_id=command.session_id, **shown))
    await notify_device(session, device.value, DENTIST, datetime.now(UTC))


@dataclass
class PushDesk:
    app: FastAPI
    database: Database
    user: UUID
    folder: Path
    push: FakePush = field(default_factory=FakePush)

    def start_secrets(self, vault: Vault) -> None:
        self.vault = vault
        self.app.state.secrets = client_of(service(vault, self.push), self.folder)

    @property
    def client(self) -> SecretsClient:
        return self.app.state.secrets

    @property
    def work(self) -> Work:
        return Work(self.database, self.user)

    @asynccontextmanager
    async def browser(self) -> AsyncIterator[AsyncClient]:
        """Another device, signed in with a passkey of its own."""
        async with self.database.transaction(user_id=self.user) as session:
            token = await signed_in_token(session)
        cookies = {SESSION_COOKIE: token}
        async with AsyncClient(transport=ASGITransport(self.app), base_url=ADDRESS, cookies=cookies) as browser:
            yield browser

    async def subscribe(self, browser: AsyncClient) -> Device:
        """As the app does: with the key of `GET /api/push`."""
        device = self.push.subscribe((await browser.get("/api/push")).json()["key"])
        assert (await self.add(browser, device)).status_code == 200
        return device

    async def add(self, browser: AsyncClient, device: Device, **changes: str) -> Response:
        body = device.subscription.model_dump() | changes
        return await browser.put("/api/push/device", headers=write_headers(), json=body)

    async def notify(self, *, lasts: timedelta = timedelta(hours=1)) -> list[UUID]:
        """Queue the notification for every device."""
        async with self.work.transaction() as session:
            until = datetime.now(UTC) + lasts
            return [await notify_device(session, each, DENTIST, until) for each in await push_devices(session)]

    async def send(self, messages: list[UUID]) -> None:
        for each in messages:
            await deliver(self.work, self.client, each)

    async def rows(self, query: str) -> list[Any]:
        async with self.work.transaction() as session:
            return list((await session.execute(text(query))).scalars())

    async def failures(self) -> list[str]:
        return await self.rows("SELECT failure FROM change_sets WHERE failure IS NOT NULL ORDER BY id")

    async def waits(self) -> list[int]:
        """In how many seconds each further try is due, about."""
        due = "EXTRACT(EPOCH FROM scheduled_at - now())::int"
        query = f"SELECT {due} FROM procrastinate_jobs WHERE task_name = 'push.send' AND scheduled_at IS NOT NULL"  # noqa: S608 - no input
        return await self.rows(f"{query} ORDER BY id")


@asynccontextmanager
async def push_desk(settings: JessSettings, database: Database, user: UUID, folder: Path) -> AsyncIterator[PushDesk]:
    app = create_app(settings)
    await app.state.secrets.close()
    desk = PushDesk(app, database, user, folder)
    desk.start_secrets(Vault.open(folder / "vault é.db", new_key()))
    yield desk
    await app.state.secrets.close()
    await app.state.database.close()


def shown(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What the device shows, without each message's id."""
    return [{name: value for name, value in each.items() if name != "id"} for each in json.loads(json.dumps(messages))]
