"""An import in its chat (features §4b): started by a word there, what was found is said, and where it is, shown."""

import asyncio
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.chat.turns import Turns
from jess.commands.models.prices import read_prices
from jess.db.database import Database
from jess.settings import JessSettings
from tests.fake_openrouter import LARGE, SMALL, calls, listed, says
from tests.importing_desk import Always, GoingThrough, going_through

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="files are read on Linux only")


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[GoingThrough]:
    async with going_through(settings, database, user_id, tmp_path, monkeypatch) as going:
        yield going


async def test_what_was_found_and_its_cost_are_said_once_in_the_chat(desk: GoingThrough) -> None:
    desk.parts, desk.left_out = {("a.md",): "tasks", ("b.md",): "scripts"}, ("cache.txt",)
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
    (tasks, scripts) = await desk.get(f"/api/imports/{(await desk.get('/api/imports'))[0]['id']}/parts")
    assert (tasks["state"], scripts["state"]) == ("asked", "waiting")
    assert (tasks["not_yet"], scripts["not_yet"]) == (False, True)


async def test_a_chat_starts_its_import_and_stops_it(desk: GoingThrough) -> None:
    desk.parts = {("a.md",): "tasks"}
    import_id = await desk.importing.add({"a.md": b"Paint"})
    whole, inner = desk.models.answers[0], desk.importing.desk.desk
    # Room for the whole conversation
    desk.models.models = [listed(each, "0.000004", "0.00002", context_length=200_000) for each in (LARGE, SMALL)]
    async with inner.database.transaction(user_id=inner.user) as session:
        await read_prices(session, inner.secrets)
    turns = Turns(inner.database, inner.secrets)
    # The API of the desk starts its turns there
    app: Any = desk.importing.desk.api._transport  # noqa: SLF001 - its app
    app.app.state.turns = turns

    async def ask(do: str) -> None:
        desk.models.answers = [calls("import_go", import_id=import_id, do=do), says("As you say.")]
        sent = await desk.write("POST", f"/api/chats/{desk.importing.chat}/messages", {"text": f"{do} it"})
        assert sent.is_success, sent.text
        await asyncio.wait_for(turns.idle(), 20)

    await ask("start")
    desk.models.answers = Always(whole)
    await desk.work()
    assert len(await desk.cards()) == 1
    await ask("stop")
    assert await desk.cards() == []
    assert (await desk.get(f"/api/imports/{import_id}"))["going"] == "stopped"
    await turns.close()
