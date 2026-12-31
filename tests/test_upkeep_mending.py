"""Scripts that fail their checks, mended by the upkeep a part at a time (tech §4.6), and what no run writes over."""

from collections.abc import AsyncIterator
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.library import changing
from jess.commands.library.published import VulnerableError
from jess.commands.library.recorded import Library
from jess.commands.upkeep import asking, scripts, scripts_run
from jess.db.database import Database
from jess.library.bench import Bench
from jess.library.checks import Checked
from jess.library.tree import LOCK, Tree
from jess.settings import DataSettings, JessSettings
from jess.tools.executor import call_tool
from tests import library_desk as checks
from tests.brain_desk import data_folder
from tests.conftest import ScratchDatabase
from tests.items import space
from tests.upkeep_desk import SHARED, Upkeep, adding, sharing, tidied, upkeep_desk

LETTER, NOTE = "library/scripts/letter.py", "library/scripts/note.py"
# In every script made here, and what mends it
BROKEN, MENDED = "plain.split() if", "plain.split(None) if"
NEWER = "# newer\n"


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data_folder(tmp_path))})


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Upkeep]:
    async with upkeep_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


def mending(name: str) -> dict[str, str]:
    script = adding(name)[0]
    return {**script, "text": script["text"].replace(BROKEN, MENDED)}


async def newer_lock(desk: Upkeep, monkeypatch: pytest.MonkeyPatch) -> bytes:
    """The lock that the index has for the library from now on, until it is the one in use."""
    lock = (await desk.in_use())[LOCK] + NEWER.encode()

    async def newer(_: Bench, library: Library) -> bytes | None:
        return None if library.in_use[LOCK] == lock else lock

    monkeypatch.setattr(scripts_run, "newer_packages", newer)
    return lock


def failing_with(lock: bytes) -> Any:  # noqa: ANN401
    """In the place of the checks: the script fails with this lock alone."""

    async def check(_: Bench, tree: Tree, *__: Any, **___: Any) -> Checked:  # noqa: ANN401
        return Checked(tree, (f"{LETTER}: a function it calls is gone",) if tree[LOCK] == lock else ())

    return check


async def test_what_still_fails_after_a_mend_is_tried_again_the_next_week(
    desk: Upkeep, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scripts, "nearly_the_same", lambda *_: False)
    await desk.write(*adding("letter"), *adding("note"))
    desk.library.as_tests = True
    monkeypatch.setattr(checks, "FAILS", BROKEN)

    # One of the two alone, then nothing for the other
    await desk.sunday(tidied(mending("letter")), tidied())
    after = await desk.in_use()
    assert (MENDED.encode() in after[LETTER], MENDED.encode() in after[NOTE]) == (True, False)
    assert (await desk.ended())[0][0] == "failed"

    await desk.sunday(tidied(mending("note")))
    assert MENDED.encode() in (await desk.in_use())[NOTE]
    assert (await desk.ended())[0][0] == "progress"
    await desk.sunday()


async def test_many_that_fail_at_once_are_mended_in_parts_and_used_together(
    desk: Upkeep, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scripts, "nearly_the_same", lambda *_: False)
    names = ["bill", "card", "letter", "memo", "note", "poem"]
    await desk.write(*(each for name in names for each in adding(name)))
    monkeypatch.setattr(checks, "FAILS", BROKEN)
    commits, shown = len(desk.library.commits()), list[int]()

    def mend(told: str) -> Any:  # noqa: ANN401
        here = [name for name in names if f"`library/scripts/{name}.py`:" in told]
        shown.append(len(here))
        return tidied(*map(mending, here))

    await desk.sunday(mend, mend)
    assert shown == [scripts.MOST_MODULES, len(names) - scripts.MOST_MODULES]
    after = await desk.in_use()
    assert all(MENDED.encode() in after[f"library/scripts/{name}.py"] for name in names)
    assert len(desk.library.commits()) == commits + 1


async def test_newer_packages_are_used_with_all_that_is_mended_for_them_and_not_again_once_undone(
    desk: Upkeep, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scripts, "nearly_the_same", lambda *_: False)
    names = ["bill", "card", "letter", "memo", "note"]
    await desk.write(*(each for name in names for each in adding(name)))
    lock = await newer_lock(desk, monkeypatch)
    before, passing = await desk.in_use(), checks.FAILS
    monkeypatch.setattr(checks, "FAILS", BROKEN)
    commits = len(desk.library.commits())
    await desk.sunday(tidied(*map(mending, names[:4])), tidied(mending("note")))
    after = await desk.in_use()
    assert after[LOCK] == lock
    assert all(MENDED.encode() in after[f"library/scripts/{name}.py"] for name in names)
    assert len(desk.library.commits()) == commits + 1

    # Those before pass without them, as they did
    monkeypatch.setattr(checks, "FAILS", passing)
    await desk.undo()
    await desk.sunday()
    assert await desk.in_use() == before


@pytest.mark.parametrize("limit", [asking.MOST_EACH_TIME, Decimal(0)])
async def test_an_unsafe_package_that_stays_is_a_failure_in_activity_each_week(
    desk: Upkeep, monkeypatch: pytest.MonkeyPatch, limit: Decimal
) -> None:
    await desk.write(*adding("letter"))
    lock = await newer_lock(desk, monkeypatch)
    monkeypatch.setattr(asking, "MOST_EACH_TIME", limit)
    before = await desk.in_use()

    async def unsafe(_: Bench, tree: Tree) -> None:
        assert tree[LOCK] != lock
        msg = "rates 1.0 has a known vulnerability (PYSEC-1), fixed in 1.1"
        raise VulnerableError(msg)

    monkeypatch.setattr(scripts_run, "vet", unsafe)
    # The newest are tried with a script that fails with them, which nothing the model says mends
    monkeypatch.setattr(changing, "check", failing_with(lock))
    await desk.sunday(*([tidied()] if limit else []))
    # Tried already, or stopped again by the limit
    await desk.sunday()
    assert await desk.in_use() == before
    failures = await desk.library.rows("SELECT failure FROM change_sets WHERE failure LIKE '%PYSEC-1%'")
    assert len(failures) == 2


async def test_a_new_shared_module_never_takes_the_place_of_one_you_wrote_that_isnt_in_use(desk: Upkeep) -> None:
    await desk.write(*adding("letter"), *adding("note"))
    yours = desk.library.path(SHARED[0]["path"])
    yours.write_text(f'"""Mine."""\n{checks.FAILS}', encoding="utf-8")
    before = await desk.in_use()
    await desk.sunday(tidied(*SHARED, sharing("letter"), sharing("note")), tidied())
    assert "own, not in use" in str(desk.routines.chats.asked()["messages"])
    assert yours.read_text(encoding="utf-8") == f'"""Mine."""\n{checks.FAILS}'
    assert await desk.in_use() == before


async def test_a_run_never_limits_a_locked_script_to_a_space(desk: Upkeep) -> None:
    chats = desk.routines.chats
    await desk.write(*adding("letter"))
    await chats.write("PUT", "/library/scripts/letter/locked", {"locked": True})
    async with chats.work.transaction() as session:
        work = await space(session, "Work")
    async with desk.library.code.run() as held:
        await call_tool(held, "scripts_read", {"names": ["letter"]})
        wrote = await desk.library.write(held, adding("letter")[:1], space_id=str(work))
    assert (wrote.content or {}).get("error") == "locked", wrote
    assert await desk.library.rows("SELECT space_id FROM library_files WHERE path = :path", path=LETTER) == [
        {"space_id": None}
    ]


async def test_no_model_is_shown_a_script_that_watches_nor_how_it_fails(
    desk: Upkeep, monkeypatch: pytest.MonkeyPatch
) -> None:
    await desk.write(*adding("watch_pass"), *adding("watch_shop"))
    before = await desk.in_use()
    # Nearly the same, then failing: each asks a model of any other script
    await desk.sunday()
    assert [result for result, _ in await desk.ended()] == ["silent", "silent"]
    monkeypatch.setattr(checks, "FAILS", BROKEN)
    await desk.sunday()
    assert (await desk.ended())[0][0] == "failed"
    assert await desk.in_use() == before
