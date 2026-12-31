"""Jess with a folder for dumps, a chat to add them to, and the worker: a dump sent, read, and what it says of it."""

import io
import tarfile
import uuid
import zipfile
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import COMMANDS, Actor, execute
from jess.commands.imports import folder
from jess.db.database import Database
from jess.settings import ImportsSettings, JessSettings
from tests.capture_desk import Capturing, capture_desk
from tests.conftest import write_headers

_CHAT = "INSERT INTO chats (id, user_id, title) VALUES (:id, jess_user_id(), 'Import my notes')"


def zipped(files: Mapping[str, str | bytes]) -> bytes:
    made = io.BytesIO()
    with zipfile.ZipFile(made, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return made.getvalue()


def tarred(*entries: tarfile.TarInfo | tuple[str, bytes]) -> bytes:
    made = io.BytesIO()
    with tarfile.open(fileobj=made, mode="w:gz") as archive:
        for each in entries:
            if isinstance(each, tarfile.TarInfo):
                archive.addfile(each)
            else:
                entry = tarfile.TarInfo(each[0])
                entry.size = len(each[1])
                archive.addfile(entry, io.BytesIO(each[1]))
    return made.getvalue()


@dataclass
class Importing:
    desk: Capturing
    chat: str
    folder: Path

    async def start(self, files: Mapping[str, int], source: str = "Old notes") -> httpx2.Response:
        body = {
            "chat_id": self.chat,
            "source": source,
            "files": [{"name": name, "size_bytes": size} for name, size in files.items()],
        }
        return await self.desk.api.post("/api/imports", json=body, headers=write_headers(str(uuid.uuid7())))

    async def send(self, import_id: str, content: bytes, number: int = 1, offset: int = 0) -> httpx2.Response:
        headers = write_headers(str(uuid.uuid7())) | {"Content-Type": "application/octet-stream"}
        path = f"/api/imports/{import_id}/files/{number}"
        return await self.desk.api.put(path, content=content, params={"offset": offset}, headers=headers)

    async def add(self, files: Mapping[str, bytes], source: str = "Old notes") -> str:
        """Sent and read."""
        started = await self.start({name: len(content) for name, content in files.items()}, source)
        assert started.status_code == 200, started.text
        import_id = started.json()["value"]["id"]
        for number, content in enumerate(files.values(), start=1):
            sent = await self.send(import_id, content, number)
            assert sent.status_code == 200, sent.text
        await self.desk.work()
        return import_id

    async def get(self, import_id: str, what: str = "") -> Any:  # noqa: ANN401 - the answer's JSON
        got = await self.desk.api.get(f"/api/imports/{import_id}{what}")
        assert got.status_code == 200, got.text
        return got.json()

    async def pieces(self, import_id: str) -> dict[str, dict[str, Any]]:
        """By where each is: `tasks.csv:2` for a row."""
        assert (await self.get(import_id))["state"] == "ready"
        pieces = await self.get(import_id, "/pieces")
        return {":".join(str(part) for part in (each["path"], each["row"]) if part): each for each in pieces}

    async def compared(self, import_id: str) -> dict[str, str]:
        return {at: each["compared"] for at, each in (await self.pieces(import_id)).items()}


@asynccontextmanager
async def import_desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Importing]:
    root = tmp_path / "ce que j'apporte à Jess"
    settings = settings.model_copy(update={"imports": ImportsSettings(root=root)})
    async with capture_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        monkeypatch.setattr(folder, "get_settings", lambda: desk.settings)
        chat = str(uuid.uuid7())
        await desk.run(_CHAT, id=chat)
        yield Importing(desk, chat, root)


async def fill_imports(session: AsyncSession) -> None:
    """A row in each table of imports."""
    await execute(session, await COMMANDS["imports.decide"].example(session), actor=Actor.YOU)
    await execute(session, await COMMANDS["imports.answer"].example(session), actor=Actor.YOU)
    await session.execute(
        text(
            "INSERT INTO import_files (import_id, number, user_id, name, size_bytes)"
            " SELECT id, 1, user_id, 'ideas.md', 1 FROM imports"
        )
    )
    await session.execute(
        text(
            "INSERT INTO import_makings (thing_id, user_id, state)"
            " SELECT id, user_id, 'waiting' FROM import_things ORDER BY id LIMIT 1"
        )
    )
    await session.execute(text("INSERT INTO import_apps (import_id, user_id) SELECT id, user_id FROM imports"))
