"""Jess with an invented app connected, the sandbox and the script library: what is there is brought over in a chat."""

import re
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, override
from uuid import UUID

import httpx2
import pytest

from jess.commands.from_apps import moving, reading
from jess.commands.from_apps.starting import start_reading
from jess.commands.models.prices import read_prices
from jess.db.database import Database
from jess.jobs import Work
from jess.sandbox import running as running_programs
from jess.settings import JessSettings
from tests import model_desk
from tests.code_desk import CodeDesk
from tests.fake_mcp import ADDRESS, HOST
from tests.fake_openrouter import LARGE, SMALL, FakeOpenRouter, Reply, calls, listed
from tests.import_desk import Importing
from tests.importing_desk import GoingThrough, going_through
from tests.invented_apps import InventedApp
from tests.library_desk import LibraryDesk, library_desk
from tests.sandbox_desk import running_sandbox

_WRITES = re.compile(r"whose tests import library\.scripts\.(\w+)")


@dataclass
class AppImport(GoingThrough):
    """`scripts`: what the model that writes them answers, in turn; the last stays. Its tests name it by `{name}`."""

    app: InventedApp = field(kw_only=True)
    library: LibraryDesk = field(kw_only=True)
    server: str = field(kw_only=True)
    scripts: list[tuple[str, str]] = field(default_factory=list, kw_only=True)
    # What it was told each time
    asked_to_write: list[str] = field(default_factory=list, kw_only=True)
    # How long Jess waited for the app, each time
    waited: list[float] = field(default_factory=list, kw_only=True)

    @override
    def _answer(self, told: str) -> Reply:
        if (name := _WRITES.search(told)) is None:
            return super()._answer(told)
        self.asked_to_write.append(told)
        code, tests = self.scripts.pop(0) if len(self.scripts) > 1 else self.scripts[0]
        return calls("final_result", code=code, tests=tests.format(name=name[1]))

    async def ask(self, bring: str | None = None) -> str:
        """Asked in the chat, and read as far as it goes without waiting."""
        inner = self.importing.desk.desk
        async with inner.database.transaction(user_id=inner.user) as session:
            started = await start_reading(session, UUID(self.importing.chat), UUID(self.server), "Tidy", bring)
        await self.work()
        return str(started)

    async def said(self) -> list[str]:
        chat = await self.get(f"/api/chats/{self.importing.chat}")
        return [each["text"] for each in chat["messages"]]

    async def row(self, import_id: str) -> dict[str, Any]:
        query = "SELECT i.state, i.going, a.* FROM imports i JOIN import_apps a ON a.import_id = i.id WHERE i.id = :id"
        return dict((await self.importing.desk.run(query, id=import_id)).mappings().one())

    async def wait_over(self) -> None:
        """The time an import waits for has come: the worker's loop takes it up."""
        await self.importing.desk.run("UPDATE import_apps SET next_try_at = now() - interval '1 second'")
        await self.look_after()


def _with_app(app: InventedApp) -> Callable[[], FakeOpenRouter]:
    class Outside(FakeOpenRouter):
        @override
        def __call__(self, request: httpx2.Request) -> httpx2.Response:
            return app(request) if request.url.host == HOST else super().__call__(request)

    return Outside


async def _connected(importing: Importing) -> str:
    """The app, connected as in Settings."""
    api: Any = importing.desk.api._transport  # noqa: SLF001 - its app
    api.app.state.secrets = importing.desk.desk.secrets
    going = GoingThrough(importing)
    body = {"name": "Tidy", "address": ADDRESS, "space_id": importing.desk.space, "way": "open"}
    added = await going.write("POST", "/api/mcp/servers", body)
    assert added.status_code == 200, added.text
    server_id = added.json()["value"]["id"]
    tried = await going.write("POST", f"/api/mcp/servers/{server_id}/try", {})
    assert tried.status_code == 200, tried.text
    return server_id


@asynccontextmanager
async def app_import_desk(  # noqa: PLR0913, PLR0917 - what stands around it
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    app: InventedApp,
    *,
    real_checks: bool = False,
) -> AsyncIterator[AppImport]:
    assert settings.data.root is not None
    monkeypatch.setattr(model_desk, "FakeOpenRouter", _with_app(app))
    async with (
        running_sandbox(tmp_path) as running,
        going_through(settings, database, user_id, tmp_path, monkeypatch) as going,
    ):
        importing, inner = going.importing, going.importing.desk.desk
        with_sandbox = importing.desk.settings.model_copy(update={"sandbox": running.settings})
        monkeypatch.setattr(running_programs, "get_settings", lambda: with_sandbox)
        monkeypatch.setattr(moving, "SecretsClient", lambda _: inner.secrets)
        monkeypatch.setattr(moving, "get_settings", lambda: with_sandbox)
        inner.outside.models = [listed(each, "0.000004", "0.00002", context_length=200_000) for each in (LARGE, SMALL)]
        async with database.transaction(user_id=user_id) as session:
            await read_prices(session, inner.secrets)
        code = CodeDesk(Work(database, user_id), inner.secrets, running, tmp_path)
        async with library_desk(code, settings.data.root, monkeypatch, real_checks=real_checks) as library:
            desk = AppImport(importing, app=app, library=library, server=await _connected(importing))

            async def wait(seconds: float) -> None:
                desk.waited.append(seconds)

            monkeypatch.setattr(reading, "pause", wait)
            yield desk
