"""Jess with a folder for what you add, the worker, and a fake OpenRouter that transcribes."""

import io
import math
import uuid
import wave
from array import array
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
import pytest
from httpx2 import ASGITransport, AsyncClient
from sqlalchemy import Result, text

from jess.api.main import create_app
from jess.api.sessions import SESSION_COOKIE
from jess.commands import Actor, execute
from jess.commands.agreement import strict_run
from jess.commands.captures import files, sorting_run, transcribing
from jess.commands.captures.sound import RATE
from jess.commands.learning import split_run
from jess.commands.runs import agents
from jess.commands.spaces import CreateSpace
from jess.commands.work_offers import look_run
from jess.db.database import Database
from jess.settings import CapturesSettings, JessSettings
from jess.worker.main import run_worker
from tests.conftest import ADDRESS, signed_in_token, write_headers
from tests.model_desk import ModelDesk, model_desk


def recording(*tones: tuple[float, int]) -> bytes:
    """A WAV file of (seconds, loudness) one after the other; loudness 0 is a silence."""
    samples = array("h")
    for seconds, loudness in tones:
        wave_ = [round(loudness * math.sin(step * math.pi / 20)) for step in range(40)]
        samples.extend((wave_ * (int(seconds * RATE) // 40 + 1))[: int(seconds * RATE)])
    file = io.BytesIO()
    with wave.open(file, "wb") as out:
        out.setparams((1, 2, RATE, 0, "NONE", ""))
        out.writeframes(samples.tobytes())
    return file.getvalue()


SHORT = recording((2, 9000))
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 20


@dataclass
class Capturing:
    api: AsyncClient
    desk: ModelDesk
    settings: JessSettings
    folder: Path
    space: str

    async def line(self, words: str, capture_id: str | None = None, **given: Any) -> httpx2.Response:  # noqa: ANN401
        capture_id = capture_id or str(uuid.uuid7())
        body = {"id": capture_id, "text": words, "source": "typed", "space_id": self.space} | given
        return await self.api.post("/api/captures", json=body, headers=write_headers(capture_id))

    async def send(
        self,
        content: bytes,
        media_type: str = "audio/wav",
        source: str = "voice",
        **given: Any,  # noqa: ANN401
    ) -> httpx2.Response:
        capture_id = str(uuid.uuid7())
        headers = write_headers(capture_id) | {"Content-Type": media_type}
        path = f"/api/captures/{capture_id}/file"
        return await self.api.post(path, content=content, params={"source": source, **given}, headers=headers)

    async def record(self, content: bytes = SHORT, **given: Any) -> str:  # noqa: ANN401
        sent = await self.send(content, **given)
        assert sent.status_code == 200, sent.text
        assert sent.json()["value"]["state"] == "waiting"
        return sent.json()["value"]["id"]

    async def read(self, capture_id: str) -> dict[str, Any]:
        return (await self.api.get(f"/api/captures/{capture_id}")).json()

    async def work(self) -> None:
        """Until nothing is due: a job may queue another as it ends."""
        due = "SELECT count(*) FROM procrastinate_jobs WHERE status = 'todo' AND coalesce(scheduled_at <= now(), true)"
        while (await self.run(due)).scalar_one():
            await run_worker(self.settings, wait=False, install_signal_handlers=False)

    async def kept(self) -> list[str]:
        return [path.name for path in self.folder.iterdir()] if self.folder.exists() else []

    async def run(self, statement: str, **values: object) -> Result[Any]:
        async with self.desk.database.transaction(user_id=self.desk.user) as session:
            return await session.execute(text(statement), values)


async def _nothing() -> None:
    """The desk closes its client itself."""


@asynccontextmanager
async def _client(
    settings: JessSettings, database: Database, desk: ModelDesk, folder: Path
) -> AsyncIterator[Capturing]:
    async with database.transaction(user_id=desk.user) as session:
        token = await signed_in_token(session)
        space = (await execute(session, CreateSpace(name="Work"), actor=Actor.YOU)).value.id
    settings = settings.model_copy(update={"captures": CapturesSettings(root=folder)})
    app = create_app(settings)
    async with AsyncClient(transport=ASGITransport(app), base_url=ADDRESS, cookies={SESSION_COOKIE: token}) as api:
        yield Capturing(api, desk, settings, folder, str(space))
    await app.state.secrets.close()
    await app.state.database.close()


@asynccontextmanager
async def capture_desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Capturing]:
    folder = tmp_path / "ce que j'ajoute à Jess"
    async with model_desk(database, user_id, tmp_path) as desk, _client(settings, database, desk, folder) as capturing:
        monkeypatch.setattr(files, "get_settings", lambda: capturing.settings)
        monkeypatch.setattr(transcribing, "SecretsClient", lambda _: desk.secrets)
        monkeypatch.setattr(agents, "SecretsClient", lambda _: desk.secrets)
        monkeypatch.setattr(sorting_run, "get_settings", lambda: capturing.settings)
        monkeypatch.setattr(strict_run, "get_settings", lambda: capturing.settings)
        monkeypatch.setattr(split_run, "get_settings", lambda: capturing.settings)
        monkeypatch.setattr(look_run, "get_settings", lambda: capturing.settings)
        monkeypatch.setattr(desk.secrets, "close", _nothing)
        yield capturing
        monkeypatch.undo()
