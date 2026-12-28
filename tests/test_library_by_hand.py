"""What you change in the script library by hand (tech §4.6): used once it passes, kept otherwise, never written over unseen."""

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands.library import changing
from jess.commands.secrets.client import SecretsClient
from jess.db.database import Database
from jess.jobs import Work
from jess.library.bench import Bench
from jess.library.checks import Checked
from jess.library.tree import PROJECT, Tree
from jess.settings import DataSettings, JessSettings, SecretsSettings
from jess.tools.executor import call_tool
from tests.brain_desk import data_folder
from tests.code_desk import code_desk
from tests.conftest import ScratchDatabase
from tests.library_desk import AMOUNTS, FAILS, FILES, SCRIPT, TOTAL, LibraryDesk, library_desk


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(
        update={"data": DataSettings(root=data_folder(tmp_path / "dätä of"))}
    )


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[LibraryDesk]:
    """With a stand-in for the checks."""
    root, work, client = settings.data.root, Work(database, user_id), SecretsClient(SecretsSettings())
    assert root is not None
    async with (
        code_desk(settings, work, client, tmp_path, monkeypatch) as code,
        library_desk(code, root, monkeypatch) as desk,
    ):
        yield desk


async def test_a_change_by_hand_that_fails_is_kept_out_of_use_and_the_last_good_version_runs(desk: LibraryDesk) -> None:
    async with desk.code.run() as held:
        assert (await desk.write(held, FILES)).status == "done"
        desk.path(TOTAL).write_text(SCRIPT + FAILS)
        # Another one, which is fine, isn't held up by it
        better = desk.path(AMOUNTS).read_text() + "\n# Mine\n"
        desk.path(AMOUNTS).write_text(better)
        ran = await desk.run(held, amounts=["1,50", "2"])
        assert ran.content["answer"] == {"total": "3.50"}, ran
        read = await call_tool(held, "scripts_read", {"names": ["total"]})
        shown = read.content["files"][0]
        assert (shown["text"], shown["users_edit"], shown["problem"]) == (SCRIPT, SCRIPT + FAILS, TOTAL)
    library = await desk.library()
    assert (library.in_use[TOTAL], library.in_use[AMOUNTS]) == (SCRIPT.encode(), better.encode())
    assert desk.path(TOTAL).read_text() == SCRIPT + FAILS
    # Mended by hand: in use at the next look
    desk.path(TOTAL).write_text(SCRIPT + "\n# Mine\n")
    async with desk.code.run() as held:
        assert (await desk.run(held, amounts=[])).status == "done"
    assert (await desk.library()).in_use[TOTAL].endswith(b"# Mine\n")


async def test_a_run_writes_over_only_what_it_read_as_it_is_now(desk: LibraryDesk) -> None:
    async with desk.code.run() as first:
        assert (await desk.write(first, FILES)).status == "done"
        # What it wrote itself, it knows
        assert (await desk.write(first, [{**FILES[0], "text": SCRIPT + "\n# 2\n"}])).status == "done"
    async with desk.code.run() as second:
        change = [{**FILES[0], "text": SCRIPT + "\n# 3\n"}]
        assert (await desk.write(second, change)).content["error"] == "read_first"
        await call_tool(second, "scripts_read", {"names": ["total"]})
        desk.path(TOTAL).write_text(SCRIPT + "\n# Mine\n")
        assert (await desk.write(second, change)).content["error"] == "read_first"
        await call_tool(second, "scripts_read", {"names": ["total"]})
        assert (await desk.write(second, change)).status == "done"
        # A version of before is still there to put back
        read = (await call_tool(second, "scripts_read", {"names": ["total"]})).content
        past = await call_tool(second, "scripts_read", {"names": ["total"], "version": read["versions"][-1]["id"]})
        assert past.content["files"][0]["text"] == SCRIPT


async def test_a_change_by_hand_that_failed_is_not_written_over_before_it_is_read(desk: LibraryDesk) -> None:
    change = [{**FILES[0], "text": SCRIPT + "\n# 2\n"}]
    async with desk.code.run() as held:
        assert (await desk.write(held, FILES)).status == "done"
        desk.path(TOTAL).write_text(SCRIPT + FAILS)
        refused = await desk.write(held, change)
        assert (refused.content["error"], refused.content["paths"]) == ("read_first", [TOTAL])
        assert desk.path(TOTAL).read_text() == SCRIPT + FAILS
        await call_tool(held, "scripts_read", {"names": ["total"]})
        assert (await desk.write(held, change)).status == "done"
    assert desk.path(TOTAL).read_text() == change[0]["text"]


async def test_a_change_by_hand_made_during_the_checks_is_taken_in_and_not_written_over(
    desk: LibraryDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    check, mine = changing.check, SCRIPT + "\n# Mine\n"

    async def meanwhile(*asked: object, **more: object) -> Checked:
        desk.path(TOTAL).write_text(mine)
        return await check(*asked, **more)  # pyright: ignore[reportArgumentType] - as it was called

    async with desk.code.run() as held:
        assert (await desk.write(held, FILES)).status == "done"
        monkeypatch.setattr(changing, "check", meanwhile)
        refused = await desk.write(held, [{**FILES[0], "text": SCRIPT + "\n# 2\n"}])
        assert refused.content["error"] == "read_first"
    assert desk.path(TOTAL).read_text() == mine
    assert (await desk.library()).in_use[TOTAL] == mine.encode()


async def test_settings_changed_by_hand_are_not_written_over_by_what_a_script_needs(
    desk: LibraryDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def with_packages(bench: Bench, tree: Tree) -> Tree:  # noqa: ARG001
        return {**tree, PROJECT: tree[PROJECT] + b"\n# One more package\n"}

    before = (await desk.library()).in_use
    mine = before[PROJECT].decode() + FAILS
    desk.path(PROJECT).write_text(mine)
    monkeypatch.setattr(changing, "with_packages", with_packages)
    async with desk.code.run() as held:
        refused = await desk.write(held, FILES)
        assert (refused.content["error"], refused.content["paths"]) == ("changed_by_hand", [PROJECT])
    assert desk.path(PROJECT).read_text() == mine
    assert (await desk.library()).in_use == before


async def test_a_change_by_hand_that_failed_is_used_once_what_it_lacked_is_there(desk: LibraryDesk) -> None:
    halves = "library/shared/halves.py"
    uses = SCRIPT.replace("from library", "from library.shared.halves import HALF\nfrom library", 1)
    async with desk.code.run() as held:
        assert (await desk.write(held, FILES)).status == "done"
        desk.path(TOTAL).write_text(uses)
        read = await call_tool(held, "scripts_read", {"names": ["total"]})
        assert halves in read.content["files"][0]["problem"]
        # It isn't checked again at each look, while nothing it stands on changed
        assert TOTAL in (await desk.library()).problems

        desk.path(halves).write_text('"""Halves."""\n\nHALF = 2\n')
        desk.path(halves.replace(".py", "_test.py")).write_text('"""Its tests."""\n')
        assert (await desk.run(held, amounts=[])).status == "done"
    library = await desk.library()
    assert (library.in_use[TOTAL], library.problems) == (uses.encode(), {})
