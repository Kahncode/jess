"""Jess with folders for the files you add and their copies, on the desk of the captures."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.sources import adding, files, reading_run
from jess.db.database import Database
from jess.settings import BackupsSettings, JessSettings, SourcesSettings
from tests.capture_desk import Capturing, capture_desk

NOTES = b"What the banker said\n\nLes taux baissent en mars. The rates go down to three percent."


@asynccontextmanager
async def source_desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Capturing]:
    kept, copies = tmp_path / "mes fichiers à moi", tmp_path / "copies à part"
    settings = settings.model_copy(
        update={"sources": SourcesSettings(root=kept, max_file_mb=1), "backups": BackupsSettings(sources=copies)}
    )
    async with capture_desk(settings, database, user_id, tmp_path, monkeypatch) as capturing:
        for module in (adding, files, reading_run):
            monkeypatch.setattr(module, "get_settings", lambda: capturing.settings)
        yield capturing


async def add(desk: Capturing, content: bytes, name: str = "notes.txt") -> str:
    sent = await desk.send(content, "application/octet-stream", "file", name=name)
    assert sent.status_code == 200, sent.text
    return sent.json()["value"]["source_id"]


async def read(desk: Capturing, source_id: str) -> dict[str, Any]:
    await desk.work()
    return (await desk.api.get(f"/api/sources/{source_id}")).json()
