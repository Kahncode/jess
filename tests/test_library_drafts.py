"""Changes to scripts and skills that wait for you (tech §4.6): kept apart, used once checked again, and undone."""

from collections.abc import Mapping
from pathlib import Path
from uuid import UUID

import pytest
from httpx2 import AsyncClient
from sqlalchemy import select, update

from jess.commands import Actor, execute, undo
from jess.commands.layer import CommandError, OnlyYoursError
from jess.commands.library import changing
from jess.commands.library.drafts import DraftKind, DraftView, KeepDraft, UseDraft, list_drafts
from jess.commands.library.recorded import Library, record_check, settle
from jess.commands.library.using_drafts import DraftOutdatedError, use_draft
from jess.commands.secrets.client import SecretsClient
from jess.db.database import Database
from jess.db.library_models import LibraryFile
from jess.db.models import Decision
from jess.db.time_models import Run
from jess.jobs import Work
from jess.library.bench import Bench
from jess.library.checks import Checked
from jess.library.tree import digest_of
from jess.settings import DataSettings, JessSettings, SecretsSettings
from tests.agent_run import agent_run
from tests.brain_desk import data_folder
from tests.conftest import ScratchDatabase, write_headers
from tests.items import space

SCRIPT, TEST = "library/scripts/greet.py", "library/scripts/greet_test.py"
FIRST = '"""Greets."""\n\nHELLO = "Hello"\n\n\nBETWEEN = 1\n\n\nBYE = "Bye"\n'
FAILS = "# This one fails its checks\n"


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data_folder(tmp_path))})


@pytest.fixture(autouse=True)
def checked_trees(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, bytes]]:
    """What was checked, by a stand-in for the checks: a library that holds `FAILS` doesn't pass."""
    seen: list[dict[str, bytes]] = []

    async def check(bench: Bench, library: Library, files: Mapping[str, bytes | None], *, tidy: bool) -> Checked:  # noqa: ARG001
        tree = library.with_files(files)
        seen.append(tree)
        problems = tuple(path for path, content in tree.items() if FAILS.encode() in content)
        async with bench.record.transaction() as session:
            await record_check(session, digest_of(tree), passed=not problems)
        return Checked(tree, problems)

    monkeypatch.setattr(changing, "checked", check)
    return seen


@pytest.fixture
def bench(database: Database, user_id: UUID) -> Bench:
    return Bench(Work(database, user_id), SecretsClient(SecretsSettings()))


def _wanted(text: str | None, **more: object) -> KeepDraft:
    files = {SCRIPT: text} | ({TEST: '"""Its tests."""\n'} if text == FIRST else {})
    said = {"why": "You asked", "different": "It greets", "before": "Nothing", "after": "Hello"}
    return KeepDraft.model_validate({"kind": DraftKind.SCRIPT, "files": files} | said | more)


async def _keep(bench: Bench, text: str | None, **more: object) -> DraftView:
    async with bench.record.transaction() as session:
        return (await execute(session, _wanted(text, **more), actor=Actor.JESS)).value


async def _in_use(bench: Bench) -> str | None:
    async with bench.record.transaction() as session:
        content = (await settle(session)).in_use.get(SCRIPT)
    return None if content is None else content.decode()


async def _waiting(bench: Bench) -> list[UUID]:
    async with bench.record.transaction() as session:
        return [each.id for each in await list_drafts(session)]


async def _carded(bench: Bench) -> list[str]:
    """The drafts with a card in the Inbox."""
    query = select(Decision.matter_key).where(Decision.state == "open").order_by(Decision.id)
    async with bench.record.transaction() as session:
        return [each.partition(":")[2] for each in (await session.execute(query)).scalars()]


async def test_a_change_waits_apart_and_undoing_its_use_has_it_wait_again(
    api: AsyncClient, bench: Bench, settings: JessSettings
) -> None:
    draft = await _keep(bench, FIRST)
    assert settings.data.root is not None
    at = settings.data.root / "skills" / SCRIPT
    assert await _in_use(bench) is None
    assert not at.exists()

    (listed,) = (await api.get("/api/library/drafts")).json()
    assert await _carded(bench) == [str(draft.id)]
    assert (listed["id"], listed["paths"], listed["from_outside"]) == (str(draft.id), [SCRIPT, TEST], False)
    used = await api.post(f"/api/library/drafts/{draft.id}/use", headers=write_headers())
    assert used.status_code == 200, used.text
    assert (await _in_use(bench), at.read_text(encoding="utf-8")) == (FIRST, FIRST)
    assert (await _waiting(bench), await _carded(bench)) == ([], [])

    async with bench.record.transaction() as session:
        await undo(session, UUID(used.json()["change_set_id"]), actor=Actor.YOU)
    assert await _in_use(bench) is None
    assert not at.exists()
    assert (await _waiting(bench), await _carded(bench)) == ([draft.id], [str(draft.id)])

    dropped = await api.post(f"/api/library/drafts/{draft.id}/drop", headers=write_headers())
    assert dropped.status_code == 200, dropped.text
    assert (await _waiting(bench), await _carded(bench)) == ([], [])


async def test_one_that_fails_its_checks_changes_nothing_and_goes_on_waiting(api: AsyncClient, bench: Bench) -> None:
    await use_draft(bench, (await _keep(bench, FIRST)).id)
    draft = await _keep(bench, FIRST + FAILS)
    refused = await api.post(f"/api/library/drafts/{draft.id}/use", headers=write_headers())
    assert (refused.status_code, refused.json()["error"]) == (422, "checks_failed")
    assert await _in_use(bench) == FIRST
    assert await _waiting(bench) == [draft.id]


async def test_one_made_on_an_older_version_is_made_again_on_the_new_one_and_checked(
    bench: Bench, checked_trees: list[dict[str, bytes]]
) -> None:
    await use_draft(bench, (await _keep(bench, FIRST)).id)
    louder = await _keep(bench, FIRST.replace('"Hello"', '"HELLO"'))
    other, same_line = (
        await _keep(bench, FIRST.replace('"Bye"', '"See you"')),
        await _keep(bench, FIRST.replace('"Hello"', '"Hi"')),
    )
    await use_draft(bench, louder.id)

    await use_draft(bench, other.id)
    both = FIRST.replace('"Hello"', '"HELLO"').replace('"Bye"', '"See you"')
    assert await _in_use(bench) == both
    assert checked_trees[-1][SCRIPT].decode() == both

    with pytest.raises(DraftOutdatedError) as refused:
        await use_draft(bench, same_line.id)
    assert refused.value.path == SCRIPT
    assert await _in_use(bench) == both
    assert await _waiting(bench) == [same_line.id]


async def test_a_run_never_uses_one_and_it_says_whether_the_run_read_someone_elses_words(
    bench: Bench,
) -> None:
    async with agent_run(bench.record, bench.client) as held:
        async with held.record.transaction() as session:
            await session.execute(update(Run).where(Run.id == held.id).values(tainted=True))
        async with held.work(frozenset({"library.keep_draft"})).transaction() as session:
            draft = (await execute(session, _wanted(FIRST), actor=Actor.JESS)).value
        assert draft.from_outside
        use = UseDraft(draft_id=draft.id, files={SCRIPT: FIRST})
        for actor in (Actor.JESS, Actor.YOU):
            with pytest.raises(CommandError):
                async with held.work(frozenset({"library.use_draft"})).transaction() as session:
                    await execute(session, use, actor=actor)
    with pytest.raises(OnlyYoursError):
        async with bench.record.transaction() as session:
            await execute(session, use, actor=Actor.JESS)
    assert await _in_use(bench) is None


async def test_one_that_only_limits_a_script_to_a_space_does_so_once_used(bench: Bench) -> None:
    await use_draft(bench, (await _keep(bench, FIRST)).id)
    async with bench.record.transaction() as session:
        home = await space(session, "Home")
    await use_draft(bench, (await _keep(bench, FIRST, space_id=home)).id)
    async with bench.record.transaction() as session:
        query = select(LibraryFile.space_id).where(LibraryFile.path == SCRIPT)
        assert (await session.execute(query)).scalar_one() == home


async def test_a_draft_of_a_skill_changes_that_skill_alone(bench: Bench) -> None:
    for path in ("prose/../library/needs.py", "prose/minutes/../../x.md", SCRIPT):
        with pytest.raises(CommandError):
            await _keep(bench, None, kind=DraftKind.SKILL, files={path: "x"})
