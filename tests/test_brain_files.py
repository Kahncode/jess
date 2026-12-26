"""The brain's files: taken back when a change fails or is cancelled, read again when edited, never outside `brain/`."""

import asyncio
import os
import threading
from collections.abc import Sequence
from pathlib import Path
from uuid import UUID

import pytest
from httpx2 import AsyncClient
from sqlalchemy import select

from jess.commands import Actor, execute, undo
from jess.commands.brain.facts import ForgetFact, RememberFact
from jess.commands.brain.files import BrainFiles, BrainUnavailableError
from jess.commands.brain.known import Confidence
from jess.commands.brain.pages import SavePage
from jess.commands.brain.paths import CORE_FACTS, BadPathError
from jess.commands.brain.recorded import OUTSIDE_EDIT, settle
from jess.commands.layer import CommandError
from jess.data_repo import Area, DataRepo
from jess.db.database import Database
from jess.db.models import ChangeSet
from jess.settings import DataSettings, JessSettings
from tests.brain_desk import CONTOSO, TEXT, contoso_page, data_folder, edit, text_of, write
from tests.conftest import ScratchDatabase, write_headers


@pytest.fixture
def data(tmp_path: Path) -> Path:
    return data_folder(tmp_path)


@pytest.fixture
def settings(migrated_database: ScratchDatabase, data: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data)})


@pytest.fixture
def contoso(data: Path) -> Path:
    return contoso_page(data)


async def test_a_file_changed_while_jess_writes_is_read_again(
    database: Database, user_id: UUID, contoso: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_file, edits = BrainFiles.write, iter([b"- By hand\n"])

    def edited_first(self: BrainFiles, path: str, content: bytes | None, *, was: bytes | None) -> None:
        if (edit := next(edits, None)) is not None:
            contoso.write_bytes(contoso.read_bytes() + edit)
        write_file(self, path, content, was=was)

    async with database.transaction(user_id=user_id) as session:
        await settle(session)
        monkeypatch.setattr(BrainFiles, "write", edited_first)
        fact = RememberFact(path=CONTOSO, text="Likes PDFs", confidence=Confidence.INFERRED)
        done = await execute(session, fact, actor=Actor.JESS)

    assert [fact.text for fact in done.value.facts][2:] == ["By hand", "Likes PDFs"]


async def test_a_transaction_that_fails_takes_its_file_back(database: Database, user_id: UUID, contoso: Path) -> None:
    async def cancelled() -> None:
        async with database.transaction(user_id=user_id) as session:
            await execute(session, ForgetFact(path=CONTOSO, text="Pays late"), actor=Actor.JESS)
            assert text_of(contoso) != TEXT
            raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await cancelled()

    assert text_of(contoso) == TEXT


@pytest.mark.parametrize("undoing", [False, True])
async def test_a_change_cancelled_while_it_is_committed_is_taken_back(
    database: Database, user_id: UUID, contoso: Path, monkeypatch: pytest.MonkeyPatch, *, undoing: bool
) -> None:
    async with database.transaction(user_id=user_id) as session:
        fact = RememberFact(path=CONTOSO, text="Likes PDFs", confidence=Confidence.INFERRED)
        done = await execute(session, fact, actor=Actor.JESS)
        recorded = (await session.execute(select(ChangeSet.id))).all()
    before = text_of(contoso)
    commit, committing, go_on = DataRepo.commit, threading.Event(), threading.Event()

    def held(self: DataRepo, area: Area, summary: str, *, within: Sequence[str] = ()) -> bool:
        if summary != OUTSIDE_EDIT:
            committing.set()
            assert go_on.wait(10)
        return commit(self, area, summary, within=within)

    async def change() -> None:
        async with database.transaction(user_id=user_id) as session:
            if undoing:
                assert done.change_set_id is not None
                await undo(session, done.change_set_id, actor=Actor.YOU)
            else:
                await execute(session, ForgetFact(path=CONTOSO, text="Pays late"), actor=Actor.JESS)

    monkeypatch.setattr(DataRepo, "commit", held)
    changing = asyncio.create_task(change())
    assert await asyncio.to_thread(committing.wait, 10)
    assert text_of(contoso) != before
    changing.cancel()
    await asyncio.sleep(0)
    changing.cancel()  # and again, while it waits
    go_on.set()
    with pytest.raises(asyncio.CancelledError):
        await changing

    assert text_of(contoso) == before
    async with database.transaction(user_id=user_id) as session:
        await settle(session)
        assert (await session.execute(select(ChangeSet.id))).all() == recorded


OUTSIDE = ["../secret.md", "notes/../../secret.md", "/etc/secret.md", "notes/.hidden.md", "people\\..\\secret.md"]


@pytest.mark.parametrize("path", OUTSIDE)
async def test_no_path_reaches_outside_the_brain(api: AsyncClient, data: Path, path: str) -> None:
    secret = data / "secret.md"
    edit(secret, "SECRET")
    query = {"path": path}
    answers = [
        await api.get("/api/brain/page", params=query),
        await api.get("/api/brain/page/history", params=query),
        await api.delete("/api/brain/page", params=query, headers=write_headers()),
        await write(api, "PUT", "/page", path=path, text="Mine", base_version=None),
        await write(api, "POST", "/pages", kind="note", name=path.removesuffix(".md"), text="Mine"),
        await write(api, "POST", "/page/facts", path=path, text="Mine"),
        await write(api, "POST", "/page/links", path=CORE_FACTS, to=path),
    ]
    assert {answer.status_code for answer in answers} == {422}
    assert "SECRET" not in "".join(answer.text for answer in answers)
    assert text_of(secret) == "SECRET"


def link_outside(brain: Path, outside: Path, linked: str) -> None:
    (outside / "notes").mkdir(parents=True)
    edit(outside / "notes" / "Secret.md", "## Facts\n- SECRET\n")
    if linked == "brain":
        brain.rmdir()
        brain.symlink_to(outside)
    elif linked == "folder":
        (brain / "notes").symlink_to(outside / "notes")
    else:
        (brain / "notes").mkdir()
        (brain / "notes" / "Secret.md").symlink_to(outside / "notes" / "Secret.md")


def everything_in(folder: Path) -> dict[str, str]:
    return {at.relative_to(folder).as_posix(): text_of(at) for at in folder.rglob("*") if at.is_file()}


@pytest.mark.skipif(os.name == "nt", reason="Windows needs a right to make links")
@pytest.mark.parametrize("linked", ["file", "folder", "brain"])
async def test_no_link_on_the_disk_is_followed(
    database: Database, user_id: UUID, data: Path, tmp_path: Path, linked: str
) -> None:
    outside, path = tmp_path / "outside", "notes/Secret.md"
    link_outside(data / "brain", outside, linked)

    store = BrainFiles(DataRepo(data))
    with pytest.raises(BrainUnavailableError):
        store.read(path)
    with pytest.raises(BrainUnavailableError):
        store.write(path, b"Mine", was=None)
    if linked != "brain":
        assert store.pages() == {}
    for command in (
        SavePage(path=path, text="Mine", base_version=None),
        ForgetFact(path=path, text="SECRET"),
        *([SavePage(path="notes/New.md", text="Mine", base_version="0" * 40)] if linked != "file" else []),
    ):
        async with database.transaction(user_id=user_id) as session:
            with pytest.raises(CommandError):
                await execute(session, command, actor=Actor.YOU)

    assert everything_in(outside) == {path: "## Facts\n- SECRET\n"}


def test_a_path_is_refused_before_the_disk_is_looked_at(tmp_path: Path) -> None:
    with pytest.raises(BadPathError):
        BrainFiles(DataRepo(tmp_path)).write("../x.md", b"Mine", was=None)
