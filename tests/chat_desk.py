"""The API with a real `secrets` and a fake OpenRouter behind it, and chats whose turns a test waits for."""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient

from jess.api.main import create_app
from jess.api.run_events import CHANNEL, follow_run, listening
from jess.api.sessions import SESSION_COOKIE
from jess.chat.turns import Turns
from jess.commands.models.prices import read_prices
from jess.db.database import Database, libpq_url
from jess.jobs import Work
from jess.settings import JessSettings
from tests.conftest import ADDRESS, signed_in_token, write_headers
from tests.fake_openrouter import LARGE, SMALL, FakeOpenRouter, listed
from tests.model_desk import ModelDesk, model_desk

WAIT = 20


@dataclass
class ChatDesk:
    models: ModelDesk
    app: FastAPI
    api: AsyncClient
    settings: JessSettings
    token: str

    @property
    def outside(self) -> FakeOpenRouter:
        return self.models.outside

    @property
    def turns(self) -> Turns:
        return self.app.state.turns

    @property
    def work(self) -> Work:
        return Work(self.models.database, self.models.user)

    async def write(self, method: str, path: str, body: Any = None, status: int = 200) -> Any:  # noqa: ANN401
        answer = await self.api.request(method, f"/api{path}", json=body, headers=write_headers())
        assert answer.status_code == status, answer.text
        return answer.json() if answer.content else None

    async def read(self, path: str) -> Any:  # noqa: ANN401
        answer = await self.api.get(f"/api{path}")
        assert answer.status_code == 200, answer.text
        return answer.json()

    async def say(self, text: str, chat_id: str | None = None, **more: Any) -> Any:  # noqa: ANN401
        """Without waiting for the reply."""
        path = "/chats" if chat_id is None else f"/chats/{chat_id}/messages"
        return await self.write("POST", path, {"text": text, **more})

    async def say_refused(self, status: int, **more: Any) -> str:  # noqa: ANN401
        """The code of why nothing was said."""
        return (await self.write("POST", "/chats", {"text": "I see this", **more}, status=status))["error"]

    async def replied(self) -> None:
        await asyncio.wait_for(self.turns.idle(), WAIT)

    async def talk(self, text: str, chat_id: str | None = None, **more: Any) -> Any:  # noqa: ANN401
        """The chat, once it replied."""
        sent = await self.say(text, chat_id, **more)
        await self.replied()
        return await self.read(f"/chats/{sent['chat_id']}")

    def asked(self, number: int = -1) -> dict[str, Any]:
        """A request the model got."""
        return json.loads(self.outside.calls[number].content)

    @asynccontextmanager
    async def follow(self, run_id: str, after: int = 0) -> AsyncIterator[AsyncIterator[dict[str, Any]]]:
        """The run's events as a client gets them."""
        async with following(
            self.settings, self.models.database, run_id, user=self.models.user, token=self.token, after=after
        ) as events:
            yield events


@asynccontextmanager
async def following(  # noqa: PLR0913 - what a stream needs
    settings: JessSettings, database: Database, run_id: str, *, user: UUID, token: str, after: int = 0
) -> AsyncIterator[AsyncIterator[dict[str, Any]]]:
    """The run's events as a client gets them, on any desk."""
    async with listening(libpq_url(settings.database.app_url()), CHANNEL) as wait:
        chunks = follow_run(database, wait, user_id=user, token=token, run_id=UUID(run_id), after=after)
        yield _events(chunks)
        await chunks.aclose()  # pyright: ignore[reportAttributeAccessIssue]


async def _events(chunks: AsyncIterator[str]) -> AsyncIterator[dict[str, Any]]:
    while True:
        try:
            chunk = await asyncio.wait_for(anext(chunks), WAIT)
        except StopAsyncIteration:
            return
        if chunk != ":\n\n":
            lines = dict(line.split(": ", 1) for line in chunk.strip().splitlines())
            yield {"event": lines["event"], "id": int(lines.get("id", 0)), "data": json.loads(lines["data"])}


async def until(events: AsyncIterator[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    """All up to the first of that kind."""
    seen = []
    async for each in events:
        seen.append(each)
        if each["event"] == kind:
            return seen
    raise AssertionError(seen)


def words_of(message: dict[str, Any]) -> str:
    """What a message of a request says, whatever its form."""
    content = message.get("content") or ""
    return content if isinstance(content, str) else "\n".join(part.get("text", "") for part in content)


@asynccontextmanager
async def chat_desk(
    settings: JessSettings, database: Database, user: UUID, folder: Path, *, context: int = 200_000
) -> AsyncIterator[ChatDesk]:
    async with model_desk(database, user, folder) as models:
        models.outside.models = [
            listed(LARGE, "0.000004", "0.00002", context_length=context),
            listed(SMALL, "0.000001", "0.000005", context_length=context),
        ]
        async with database.transaction(user_id=user) as session:
            await read_prices(session, models.secrets)
            token = await signed_in_token(session)
        app = create_app(settings)
        await app.state.secrets.close()
        app.state.secrets = models.secrets
        app.state.turns = Turns(app.state.database, models.secrets)
        transport, cookies = ASGITransport(app=app), {SESSION_COOKIE: token}
        async with AsyncClient(transport=transport, base_url=ADDRESS, cookies=cookies) as api:
            yield ChatDesk(models, app, api, settings, token)
        await asyncio.wait_for(app.state.turns.close(), WAIT)
        await app.state.database.close()
