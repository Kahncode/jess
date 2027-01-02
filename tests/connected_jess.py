"""Jess's API with a Google account to connect: what you do in Settings and at Google, for the tests."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from httpx2 import ASGITransport, AsyncClient, Request, Response

from jess.api.main import create_app
from jess.api.sessions import SESSION_COOKIE
from jess.chat.turns import Turns
from jess.commands import Actor, execute
from jess.commands.models.choosing import PickModels
from jess.commands.models.prices import read_prices
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.recording import record_secret_events
from jess.commands.spaces import CreateSpace
from jess.db.database import Database
from jess.settings import JessSettings
from jess_secrets.crypto import new_key
from jess_secrets.vault import Vault
from shared.models_contract import PLACE_HOSTS, Place
from shared.secrets_contract import VALUE_MEDIA_TYPE
from shared.sign_in_contract import REDIRECT_PATH
from tests.conftest import ADDRESS, signed_in_token, write_headers
from tests.egress_stand_in import StandInEgress
from tests.fake_google import CLIENT, FakeGoogle
from tests.fake_mcp import HOST, SIGN_IN_HOST, FakeMcp
from tests.fake_openrouter import KEY, LARGE, SMALL, picked
from tests.secrets_service import client_of, details, service

VALUE_HEADERS = {"Origin": ADDRESS, "X-Jess-CSRF": "1", "Content-Type": VALUE_MEDIA_TYPE}


@asynccontextmanager
async def connected_jess(  # noqa: PLR0913 - what is beyond it
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    folder: Path,
    models: Callable[[Request], Response] | None = None,
    *,
    server: FakeMcp | None = None,
    egress: StandInEgress | None = None,
) -> AsyncIterator[ConnectedJess]:
    """
    Jess's API, signed in, with the real `secrets` service and a fake Google beyond it. The vault is in `folder`.

    `models`: a fake OpenRouter beside Google, whose key and models are then set up. `server`: a fake MCP server.
    `egress`: what is in the place of the sandbox's proxy, and asks this `secrets` what a run may reach.
    """
    async with database.transaction(user_id=user_id) as session:
        token = await signed_in_token(session)
        space = await execute(session, CreateSpace(name="Personal"), actor=Actor.YOU)
    google = FakeGoogle()
    app = create_app(settings)
    await app.state.secrets.close()
    vault = Vault.open(folder / "vault.db", new_key())

    def outside(request: Request) -> Response:
        if server is not None and request.url.host in {HOST, SIGN_IN_HOST}:
            return server(request)
        return (
            models(request)
            if models is not None and request.url.host == PLACE_HOSTS[Place.OPENROUTER]
            else google(request)
        )

    there = service(vault, outside, proxy=egress and egress.known_as)
    if egress is not None:
        egress.secrets = there
    secrets = client_of(there, folder)
    app.state.secrets = app.state.database.through = secrets
    if models is not None:
        vault.store(user=user_id, details=details(), value=KEY)
        async with database.transaction(user_id=user_id) as session:
            await record_secret_events(session, secrets)
            await read_prices(session, secrets)
            await execute(session, PickModels(main=picked(LARGE), cheap=picked(SMALL)), actor=Actor.YOU)
        app.state.turns = Turns(app.state.database, secrets)
    transport, cookies = ASGITransport(app), {SESSION_COOKIE: token}
    async with (
        AsyncClient(transport=transport, base_url=ADDRESS, cookies=cookies) as api,
        AsyncClient(transport=transport, base_url=ADDRESS) as returning,
    ):
        yield ConnectedJess(api, returning, google, space.value.id, secrets, app.state.turns)
    await app.state.turns.close()
    await app.state.secrets.close()
    await app.state.database.close()


@dataclass
class ConnectedJess:
    api: AsyncClient
    # As the browser comes back from Google: from another site, so without the session's cookie
    returning: AsyncClient
    google: FakeGoogle
    space: UUID
    secrets: SecretsClient
    # The chats' replies under way
    turns: Turns

    async def write(self, path: str, body: dict[str, Any] | None = None) -> Response:
        return await self.api.post(path, headers=write_headers(), json=body or {})

    async def add(self) -> str:
        """A connection with its app's client ID and secret."""
        body = {"provider": "google", "kind": "personal", "space_id": str(self.space)}
        connection_id = (await self.write("/api/connections", body)).json()["value"]["id"]
        saved = await self.give_client(connection_id)
        assert saved.status_code == 200, saved.text
        return connection_id

    async def give_client(self, connection_id: str, value: str = CLIENT) -> Response:
        opened = await self.write(f"/api/connections/{connection_id}/client/fields")
        return await self.api.post(opened.json()["path"], headers=VALUE_HEADERS, content=value.encode())

    async def address(self, connection_id: str) -> str:
        return (await self.write(f"/api/connections/{connection_id}/sign-in")).json()["address"]

    async def come_back(self, brought: dict[str, str]) -> dict[str, str]:
        """What the page is told, once the redirect was followed."""
        back = await self.returning.get(REDIRECT_PATH, params=brought)
        assert back.status_code == 303, back.text
        to = urlsplit(back.headers["location"])
        assert (to.netloc, to.path) == ("", "/settings/connections")
        return {name: value for name, (value,) in parse_qs(to.query).items()}

    async def sign_in(self, connection_id: str, account: str, **given: str) -> dict[str, str]:
        return await self.come_back(self.google.consent(await self.address(connection_id), account, **given))

    async def test(self, connection_id: str) -> dict[str, Any]:
        tried = await self.write(f"/api/connections/{connection_id}/test")
        assert tried.status_code == 200, tried.text
        return tried.json()["value"]

    async def remove(self, connection_id: str) -> dict[str, Any]:
        removed = await self.api.delete(f"/api/connections/{connection_id}", headers=write_headers())
        assert removed.status_code == 200, removed.text
        return removed.json()["value"]

    async def catch_up(self, connection_id: str) -> dict[str, Any]:
        done = await self.write(f"/api/connections/{connection_id}/catch-up")
        assert done.status_code == 200, done.text
        return done.json()["value"]

    async def cards(self) -> list[dict[str, Any]]:
        """The Inbox's open cards."""
        inbox = (await self.api.get("/api/decisions")).json()
        return [card for group in inbox.values() for card in group]

    async def list(self) -> list[dict[str, Any]]:
        return (await self.api.get("/api/connections")).json()
