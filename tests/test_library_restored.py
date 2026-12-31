"""
Going back to a time, and a restore on a new server (tech §2.8), with a library, a change that waits and what code may reach.

The database is dumped and loaded for real, the files come from the data repository or its bundle, and what going back
keeps of now is the host tools' own SQL.
"""

import asyncio
import shutil
import subprocess
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from uuid import UUID

import psycopg
import pytest
from jess_host.go_back import kept
from psycopg import sql
from sqlalchemy import text
from sqlalchemy.engine import URL

from jess.commands.library import files as library_files
from jess.commands.library.drafts import list_drafts
from jess.commands.library.services import TakeBackHost
from jess.commands.library.using_drafts import use_draft
from jess.commands.secrets.client import SecretsClient
from jess.data_repo import DataRepo
from jess.db.database import Database
from jess.db.pause import PauseState, set_pause
from jess.jobs import Work
from jess.library.bench import Bench
from jess.settings import DataSettings, JessSettings, SecretsSettings
from jess.tools.executor import call_tool
from shared.egress_contract import Egress, StartEgress
from tests.brain_desk import data_folder
from tests.code_desk import code_desk
from tests.conftest import ScratchDatabase
from tests.databases import libpq
from tests.library_desk import FILES, SCRIPT, TOTAL, LibraryDesk, library_desk, on_a_new_server, still_runs
from tests.script_desk import HOST, allow, keep, you

OTHER = "api.parcelly.example"
_TAINT = text("UPDATE runs SET tainted = true WHERE id = :id")
TWICE = SCRIPT.replace("total=sum(", "total=2 * sum(")


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(
        update={"data": DataSettings(root=data_folder(tmp_path / "dätä of"))}
    )


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[LibraryDesk]:
    async def start(_: SecretsClient, wanted: StartEgress) -> Egress:  # noqa: ARG001
        return Egress(token="a-token", placeholders={})  # noqa: S106 - invented

    monkeypatch.setattr(SecretsClient, "start_egress", start)
    root, client = settings.data.root, SecretsClient(SecretsSettings())
    assert root is not None
    async with (
        code_desk(settings, Work(database, user_id), client, tmp_path, monkeypatch) as code,
        library_desk(code, root, monkeypatch) as desk,
    ):
        yield desk


def _run(url: URL, *argv: str, given: str = "") -> str:
    program = shutil.which(argv[0])
    assert program is not None
    done = subprocess.run(  # noqa: S603 - the PostgreSQL tools, on a scratch database
        [program, *argv[1:], "--dbname", libpq(url)],
        input=given,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout


def _load(url: URL, dumped: str) -> None:
    """Every row as it was, and none since. The schema is the same: the host tools bring both to the release's."""
    with psycopg.connect(libpq(url)) as admin:
        found = admin.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall()
        tables = sql.SQL(", ").join(sql.Identifier("public", name) for (name,) in found)
        emptied = sql.SQL("TRUNCATE {};").format(tables).as_string(admin)
    before = f"\\set ON_ERROR_STOP on\nBEGIN;\nSET LOCAL session_replication_role = replica;\n{emptied}\n"
    _run(url, "psql", "--no-psqlrc", "--quiet", given=f"{before}{dumped}\nCOMMIT;\n")


async def _use_the_draft(desk: LibraryDesk) -> None:
    async with desk.code.work.transaction() as session:
        (draft,) = await list_drafts(session)
    await use_draft(Bench(desk.code.work, desk.code.client), draft.id)


async def _change_it_all(desk: LibraryDesk) -> None:
    """What you did since: the draft used, the service taken back, and another allowed."""
    await _use_the_draft(desk)
    assert TWICE.encode() in (await desk.library()).in_use.values()
    await you(desk, TakeBackHost(host=HOST))
    await allow(desk, OTHER)


async def _wait_with_a_draft(desk: LibraryDesk) -> None:
    async with desk.code.run() as held:
        async with desk.code.work.transaction() as session:
            await session.execute(_TAINT, {"id": held.id})
        await call_tool(held, "scripts_read", {"names": ["total"]})
        said = {"different": "It counts twice", "before": "2", "after": "4"}
        wrote = await desk.write(held, [{"path": TOTAL, "text": TWICE}], **said)
    assert wrote.content["waits"] is not None, wrote.content


@pytest.mark.parametrize("on_a_new", [False, True], ids=["go-back", "restore"])
async def test_the_library_what_waits_and_the_services_come_back_together_as_they_were(
    desk: LibraryDesk,
    migrated_database: ScratchDatabase,
    database: Database,
    monkeypatch: pytest.MonkeyPatch,
    *,
    on_a_new: bool,
) -> None:
    repo, bundle, url = DataRepo(desk.data), desk.data.parent / "library é.bundle", migrated_database.admin_url
    async with desk.code.run() as held:
        assert (await desk.write(held, FILES)).status == "done"
    await keep(desk, "sends", 'said.append("ran")', tools=["items_search"], hosts=[HOST])
    await keep(desk, "parcels", 'said.append("ran")', tools=["items_search"], hosts=[OTHER])
    await allow(desk)
    await _wait_with_a_draft(desk)
    files, then = (await desk.library()).in_use, datetime.now(UTC)
    await asyncio.to_thread(repo.write_bundle, bundle)
    dumped = await asyncio.to_thread(_run, url, "pg_dump", "--data-only", "--schema=public")

    later = partial(DataRepo, clock=lambda: then + timedelta(hours=1))
    monkeypatch.setattr(library_files, "DataRepo", later)
    await _change_it_all(desk)

    if on_a_new:
        await asyncio.to_thread(_load, url, dumped)
        await asyncio.to_thread(on_a_new_server, desk.data, bundle)
    else:
        kept_now = await asyncio.to_thread(_run, url, *kept.dump_arguments())
        await asyncio.to_thread(_load, url, dumped)
        await asyncio.to_thread(_run, url, "psql", "--no-psqlrc", "--quiet", given=kept.BEFORE + kept_now + kept.AFTER)
        await asyncio.to_thread(later(desk.data).go_back, then)
        async with database.transaction(ignore_pause=True) as session:
            await set_pause(session, PauseState.NONE)

    assert {path: desk.path(path).read_bytes() for path in files} == files
    assert (await desk.library()).in_use == files
    await still_runs(desk)
    async with desk.code.run() as held:
        assert (await desk.run(held, "sends")).status == "done"
        refused = await desk.run(held, "parcels")
        assert (refused.content["error"], refused.content["hosts"]) == ("waits_for_host", [OTHER])
    await _use_the_draft(desk)
    async with desk.code.run() as held:
        assert (await desk.run(held, amounts=["2"])).content["answer"] == {"total": "4"}
