"""An import in its chat (features §4b): started by a word there, what was found is said, and where it is, shown."""

import sys
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest

from jess.db.database import Database
from jess.settings import JessSettings
from tests.importing_desk import GoingThrough, going_through

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="files are read on Linux only")


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[GoingThrough]:
    async with going_through(settings, database, user_id, tmp_path, monkeypatch) as going:
        yield going


async def test_what_was_found_and_its_cost_are_said_once_in_the_chat(desk: GoingThrough) -> None:
    desk.parts, desk.left_out = {("a.md",): "tasks", ("b.md",): "notes"}, ("cache.txt",)
    await desk.start({"a.md": b"Paint", "b.md": b"A boat", "cache.txt": b"old"})
    chat = await desk.get(f"/api/chats/{desk.importing.chat}")
    (said,) = [each["text"] for each in chat["messages"]]
    assert "grouped it in 2 parts" in said
    assert "1 task part: The tasks" in said
    assert "left out 1" in said
    assert "costs about {{amount:0.01 USD}}" in said
    assert "those parts wait" in said
    # Both of its runs ended
    assert chat["work"] == []
    (tasks, notes) = await desk.get(f"/api/imports/{(await desk.get('/api/imports'))[0]['id']}/parts")
    assert (tasks["state"], notes["state"]) == ("asked", "waiting")
