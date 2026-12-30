"""Runs that work with code and files: a folder of workspaces, one of sources, and the sandbox's service behind."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.commands.runs.leases import HeldRun, NewRun, RunKind, hold, open_run
from jess.commands.secrets.client import SecretsClient
from jess.commands.sources import adding, files
from jess.commands.workspaces import folder, room
from jess.jobs import Work
from jess.sandbox import running as running_programs
from jess.settings import JessSettings, SourcesSettings, WorkspacesSettings
from jess.tools.executor import Answered, call_tool
from jess.tools.grants import grants_for
from tests.sandbox_desk import Running, running_sandbox


@dataclass
class CodeDesk:
    work: Work
    client: SecretsClient
    sandbox: Running
    root: Path

    @asynccontextmanager
    async def run(self, item_id: UUID | None = None, trigger: Any = "background") -> AsyncIterator[HeldRun]:  # noqa: ANN401
        async with self.work.transaction() as session:
            parent = await open_run(session, NewRun(RunKind.AGENT, "background")) if trigger == "run" else None
            routine = "tests.agent" if trigger == "test_fire" else None
            grants = grants_for(RunKind.AGENT, trigger)
            new = NewRun(RunKind.AGENT, trigger, grants, routine, parent_run_id=parent, item_id=item_id)
            run_id = await open_run(session, new)
        async with hold(self.work, self.client, run_id) as held:
            yield held

    async def python(self, held: HeldRun, code: str, **more: Any) -> Answered:  # noqa: ANN401
        return await call_tool(held, "code_run", {"language": "python", "code": code, **more})

    async def tainted(self, held: HeldRun) -> bool:
        async with self.work.transaction() as session:
            query = text("SELECT tainted FROM runs WHERE id = :id")
            return (await session.execute(query, {"id": held.id})).scalar_one()

    async def source(self, content: bytes, name: str) -> UUID:
        """A file you added, once it was read."""
        async with self.work.transaction() as session:
            source = await adding.add_source(session, name, content, None)
            await session.execute(text("UPDATE sources SET state = 'ready' WHERE id = :id"), {"id": source.id})
        return source.id

    def folder(self) -> Path:
        """The one workspace there is."""
        (there,) = self.root.iterdir()
        return there


@asynccontextmanager
async def code_desk(  # noqa: PLR0913, PLR0917 - what stands around it
    settings: JessSettings,
    work: Work,
    client: SecretsClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    limits: dict[str, int] | None = None,
    **sandbox: Any,  # noqa: ANN401
) -> AsyncIterator[CodeDesk]:
    root = tmp_path / "les fichiers à moi"
    async with running_sandbox(tmp_path, **sandbox) as running:
        ours = settings.model_copy(
            update={
                "sandbox": running.settings,
                "sources": SourcesSettings(root=tmp_path / "mes sources"),
                "workspaces": WorkspacesSettings(root=root, **(limits or {})),
            }
        )
        for module in (adding, files, folder, room, running_programs):
            monkeypatch.setattr(module, "get_settings", lambda: ours)
        yield CodeDesk(work, client, running, root)
