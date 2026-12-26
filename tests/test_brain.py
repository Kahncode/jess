"""The brain through the API and the command layer: files, commits, undo and Activity kept together, never outside `brain/`."""

import asyncio
import os
import subprocess
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from httpx2 import AsyncClient

from jess.commands import COMMANDS, Actor, execute, undo
from jess.commands.brain.facts import ForgetFact, RememberFact
from jess.commands.brain.files import BrainFiles, BrainUnavailableError
from jess.commands.brain.known import Confidence
from jess.commands.brain.pages import BrainCommand, PageChangedError, SavePage
from jess.commands.brain.paths import CORE_FACTS, BadPathError
from jess.commands.brain.recorded import CORE_FACTS_CAP, CoreFactsFullError, settle
from jess.commands.layer import CommandError
from jess.commands.undo import ChangedSinceError
from jess.data_repo import Area, DataRepo
from jess.db.database import Database
from jess.settings import DataSettings, JessSettings
from tests.conftest import ScratchDatabase, write_headers

CONTOSO = "companies/Contoso.md"
TEXT = """---
type: company
---
A client.

## Facts
- Pays late (worked out, 4 invoices, 2026-12-01)
- Moves in March (claimed by an email, 2026-12-10)
"""


@pytest.fixture
def data(tmp_path: Path) -> Path:
    folder = tmp_path / "srv jess é" / "data"
    folder.mkdir(parents=True)
    DataRepo(folder).create()
    return folder


@pytest.fixture
def settings(migrated_database: ScratchDatabase, data: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data)})


@pytest.fixture
def contoso(data: Path) -> Path:
    """A page Jess wrote, committed."""
    path = data / "brain" / CONTOSO
    path.parent.mkdir()
    path.write_bytes(TEXT.encode())
    DataRepo(data).commit(Area.BRAIN, "as it was")
    return path


def text_of(path: Path) -> str:
    return path.read_bytes().decode()


def edit(path: Path, text: str) -> None:
    path.write_bytes(text.encode())


def log(data: Path) -> list[str]:
    command = ["git", "-C", str(data), "log", "--format=%s"]
    return subprocess.run(command, check=True, capture_output=True, encoding="utf-8").stdout.splitlines()  # noqa: S603


def files(data: Path) -> dict[str, bytes]:
    return BrainFiles(DataRepo(data)).pages()


def ok(answer: Any) -> Any:  # noqa: ANN401
    assert answer.status_code == 200, answer.text
    return answer.json()


async def write(api: AsyncClient, method: str, route: str, **body: Any) -> Any:  # noqa: ANN401
    return await api.request(method, f"/api/brain{route}", json=body, headers=write_headers())


async def test_a_page_is_created_read_edited_and_undone_in_the_app(api: AsyncClient, data: Path) -> None:
    ok(await write(api, "POST", "/pages", kind="person", name="Marta", text="At [[Contoso]]."))
    made = ok(
        await write(api, "POST", "/pages", kind="company", name="Contoso", text="A client.\n\n## Facts\n- Pays late")
    )
    page = made["value"]
    assert (page["path"], page["kind"], page["summary"]) == (CONTOSO, "company", "A client.")
    assert [(f["text"], f["confidence"]) for f in page["facts"]] == [("Pays late", "stated")]
    assert [link["path"] for link in page["linked_from"]] == ["people/Marta.md"]
    assert (await write(api, "POST", "/pages", kind="company", name="contoso")).json()["error"] == "page_exists"

    linked = ok(await write(api, "POST", "/page/links", path=CONTOSO, to="people/Marta.md"))
    assert linked["value"]["links"] == [{"name": "Marta", "path": "people/Marta.md"}]
    ok(await write(api, "POST", "/page/facts", path=CONTOSO, text="Wants\nPDFs"))
    ok(await write(api, "POST", "/page/facts/correct", path=CONTOSO, fact_text="Pays late", text="Pays on time"))
    gone = ok(await write(api, "POST", "/page/facts/forget", path=CONTOSO, text="Wants PDFs"))
    assert "PDFs" not in text_of(data / "brain" / CONTOSO)
    assert "PDFs" not in "".join(log(data))

    tree = ok(await api.get("/api/brain"))
    assert {folder["path"]: folder["count"] for folder in tree["folders"]} == {
        "people": 1,
        "companies": 1,
        "projects": 0,
        "notes": 0,
    }
    history = ok(await api.get("/api/brain/page/history", params={"path": CONTOSO}))
    assert len(history) == 5

    ok(await api.post(f"/api/activity/{gone['change_set_id']}/undo", headers=write_headers()))
    read = ok(await api.get("/api/brain/page", params={"path": CONTOSO}))
    assert [fact["text"] for fact in read["facts"]] == ["Pays on time", "Wants PDFs"]
    entries = (ok(await api.get("/api/activity")))["entries"]
    assert [(e["actor"], e["changes"][0]["name"]) for e in entries[:2]] == [("you", CONTOSO)] * 2


async def test_a_save_marks_only_your_lines_and_is_refused_over_a_newer_one(
    api: AsyncClient, database: Database, user_id: UUID, contoso: Path
) -> None:
    page = ok(await api.get("/api/brain/page", params={"path": CONTOSO}))
    async with database.transaction(user_id=user_id) as session:
        guess = RememberFact(path=CONTOSO, text="Likes PDFs", confidence=Confidence.INFERRED, source="3 quotes")
        await execute(session, guess, actor=Actor.JESS)

    mine = page["text"].replace("Moves in March", "Moves in April")
    refused = await write(api, "PUT", "/page", path=CONTOSO, text=mine, base_version=page["version"])
    assert refused.status_code == 409
    assert refused.json()["yours"] == mine
    current = refused.json()["current"]
    assert current["text"] == text_of(contoso)
    assert "Likes PDFs" in current["text"]

    mine = current["text"].replace("Moves in March", "Moves in April")
    saved = ok(await write(api, "PUT", "/page", path=CONTOSO, text=mine, base_version=current["version"]))
    assert [(f["text"], f["confidence"], f["source"]) for f in saved["value"]["facts"]] == [
        ("Pays late", "inferred", "4 invoices"),
        ("Moves in April", "stated", None),
        ("Likes PDFs", "inferred", "3 quotes"),
    ]


@pytest.mark.parametrize("name", sorted(name for name, each in COMMANDS.items() if issubclass(each, BrainCommand)))
async def test_each_command_and_its_undo_are_one_commit_each(
    database: Database, user_id: UUID, data: Path, name: str
) -> None:
    async with database.transaction(user_id=user_id) as session:
        command = await COMMANDS[name].example(session)
    before, commits = files(data), len(log(data))

    async with database.transaction(user_id=user_id) as session:
        done = await execute(session, command, actor=Actor.JESS)
    assert done.change_set_id is not None
    assert files(data) != before
    assert len(log(data)) == commits + 1

    async with database.transaction(user_id=user_id) as session:
        await undo(session, done.change_set_id, actor=Actor.YOU)
    assert files(data) == before
    assert len(log(data)) == commits + 2


async def test_what_you_changed_by_hand_is_committed_as_yours_before_a_write_of_jess(
    api: AsyncClient, database: Database, user_id: UUID, data: Path, contoso: Path
) -> None:
    async with database.transaction(user_id=user_id) as session:
        first = await execute(
            session, RememberFact(path=CONTOSO, text="Likes PDFs", confidence=Confidence.INFERRED), actor=Actor.JESS
        )
    edit(contoso, text_of(contoso).replace("Pays late", "Pays very late"))
    edit(contoso.parent / "Northwind.md", "By hand\n")

    async with database.transaction(user_id=user_id) as session:
        assert first.change_set_id is not None
        with pytest.raises(ChangedSinceError):
            await undo(session, first.change_set_id, actor=Actor.YOU)
        done = await execute(session, ForgetFact(path=CONTOSO, text="Moves in March"), actor=Actor.JESS)

    assert [(fact.text, fact.confidence) for fact in done.value.facts] == [
        ("Pays very late", "stated"),
        ("Likes PDFs", "inferred"),
    ]
    assert log(data)[:2] == ['brain: Forgot a fact about "Contoso"', "brain: outside edit"]
    entries = (ok(await api.get("/api/activity")))["entries"]
    assert [entry["actor"] for entry in entries[:2]] == ["jess", "you"]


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


@pytest.mark.parametrize("actor", [Actor.YOU, Actor.JESS])
async def test_the_core_facts_never_grow_over_their_cap(
    database: Database, user_id: UUID, data: Path, actor: Actor
) -> None:
    async with database.transaction(user_id=user_id) as session:
        fact = RememberFact(path=CORE_FACTS, text="Speaks French", confidence=Confidence.STATED)
        core = (await execute(session, fact, actor=actor)).value
        full = core.text + "x" * (CORE_FACTS_CAP - len(core.text))
        core = (
            await execute(session, SavePage(path=CORE_FACTS, text=full, base_version=core.version), actor=actor)
        ).value
    before, commits = files(data), log(data)

    for command in (
        SavePage(path=CORE_FACTS, text=f"{full}x", base_version=core.version),
        fact.model_copy(update={"text": "Speaks Spanish"}),
    ):
        async with database.transaction(user_id=user_id) as session:
            with pytest.raises(CoreFactsFullError) as refused:
                await execute(session, command, actor=actor)
        assert refused.value.details()["length"] > CORE_FACTS_CAP
        assert (files(data), log(data)) == (before, commits)


async def test_a_page_deleted_meanwhile_refuses_a_save_with_its_text(
    database: Database, user_id: UUID, contoso: Path
) -> None:
    async with database.transaction(user_id=user_id) as session:
        await settle(session)
        await asyncio.to_thread(contoso.unlink)
        with pytest.raises(PageChangedError) as refused:
            await execute(session, SavePage(path=CONTOSO, text="Mine", base_version="0" * 40), actor=Actor.YOU)
    assert refused.value.details() == {"yours": "Mine", "current": {"text": None, "version": None}}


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
