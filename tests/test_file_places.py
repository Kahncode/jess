"""The places of projects' files (tech §4.9): one set of tests for every place, then what is the one in Jess's own."""

import hashlib
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID, uuid7

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.project_files.commands import staged
from jess.commands.project_files.in_jess import InJess
from jess.commands.project_files.paths import checked_path
from jess.commands.project_files.places import (
    DRIVE,
    PLACES,
    BadPathError,
    DiskFullError,
    Kept,
    Made,
    NoSuchProjectFileError,
    OldVersionError,
    PathTakenError,
    Place,
    place_of,
)
from jess.db.database import Database, data_root
from tests.drive_place_desk import drive_place

# Of the test, as is the other one
PROJECT, OTHER = uuid7(), uuid7()
YOU, JESS = Made("you", untrusted=True), Made("jess", untrusted=False)
PICTURE = b"\x89PNG\r\n\0 a hull, sanded"


@pytest.fixture(autouse=True)
async def _projects(
    request: pytest.FixtureRequest, database: Database, user_id: UUID, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[None]:
    """Two projects, in a space with a Google account when the place is there."""
    given = getattr(request.node, "callspec", None)
    if given is None or given.params.get("name") != DRIVE:
        yield
        return
    async with drive_place(
        request.getfixturevalue("settings"), database, user_id, request.getfixturevalue("tmp_path")
    ) as desk:
        monkeypatch.setattr(sys.modules[__name__], "PROJECT", await desk.project("Hull"))
        monkeypatch.setattr(sys.modules[__name__], "OTHER", await desk.project("Hull"))
        yield


@pytest.fixture
async def session(database: Database, user_id: UUID) -> AsyncIterator[AsyncSession]:
    async with database.transaction(user_id=user_id) as session:
        yield session


async def _read(place: Place, path: str, version: str | None = None) -> bytes:
    held = await place.read(PROJECT, path, version)
    with held.file:
        content = held.file.read()
    assert held.size == len(content)
    return content


async def _save(session: AsyncSession, place: Place, path: str, content: bytes, was: str | None = None) -> str:
    new = await staged(session, content)
    try:
        return (await place.save(PROJECT, path, new, was, YOU if was is None else JESS)).version
    finally:
        new.unlink(missing_ok=True)


@pytest.mark.parametrize("name", sorted(PLACES))
@pytest.mark.parametrize("path", ["hull/plan é.md", "hull/picture.PNG"])
async def test_a_place_keeps_every_version_of_a_file(session: AsyncSession, name: str, path: str) -> None:
    place = place_of(session, name)
    first = await _save(session, place, path, PICTURE)
    second = await _save(session, place, path, b"", first)
    (kept,) = await place.files(PROJECT, {path: second})
    assert (kept.path, kept.version, kept.size) == (path, second, 0)
    with pytest.raises(PathTakenError):
        await _save(session, place, path, b"another")

    renamed = await place.rename(PROJECT, path, f"the {path}", second, YOU)
    path = renamed.path
    back = await place.bring_back(PROJECT, path, first, renamed.version, YOU)
    versions = await place.versions(PROJECT, path)
    assert [each.id for each in versions] == [back.version, renamed.version, second, first]
    assert [each.made for each in versions] == [YOU, YOU, JESS, YOU]
    assert await _read(place, path) == await _read(place, path, first) == PICTURE
    assert await _read(place, path, second) == b""

    await place.remove(PROJECT, path, back.version, YOU)
    assert await place.files(PROJECT) == []
    with pytest.raises(NoSuchProjectFileError):
        await _read(place, path)


@pytest.mark.parametrize("name", sorted(PLACES))
async def test_a_change_from_an_old_version_is_refused_and_nothing_is_lost(session: AsyncSession, name: str) -> None:
    place = place_of(session, name)
    first = await _save(session, place, "plan.md", b"first")
    second = await _save(session, place, "plan.md", b"second", first)
    for change in (
        lambda: _save(session, place, "plan.md", b"mine", first),
        lambda: place.bring_back(PROJECT, "plan.md", first, first, YOU),
        lambda: place.rename(PROJECT, "plan.md", "other.md", first, YOU),
        lambda: place.remove(PROJECT, "plan.md", first, YOU),
    ):
        with pytest.raises(OldVersionError) as refused:
            await change()
        assert refused.value.current == second
    assert await _read(place, "plan.md") == b"second"


@pytest.mark.parametrize("name", sorted(PLACES))
@pytest.mark.parametrize("change", ["add", "save", "bring_back", "rename", "rename_under_itself", "remove", "put_back"])
async def test_a_transaction_that_fails_takes_its_change_back(
    database: Database, user_id: UUID, name: str, change: str
) -> None:
    async with database.transaction(user_id=user_id) as session:
        first = await _save(session, place_of(session, name), "picture.png", PICTURE)
        second = await _save(session, place_of(session, name), "picture.png", b"\0second", first)
    with pytest.raises(ZeroDivisionError):  # noqa: PT012 - the transaction is what fails
        async with database.transaction(user_id=user_id) as session:
            place = place_of(session, name)
            if change == "add":
                await _save(session, place, "new.md", b"new")
            elif change == "save":
                await _save(session, place, "picture.png", b"\0third", second)
            elif change == "bring_back":
                await place.bring_back(PROJECT, "picture.png", first, second, YOU)
            elif change == "rename":
                await place.rename(PROJECT, "picture.png", "other.png", second, YOU)
            elif change == "rename_under_itself":
                await place.rename(PROJECT, "picture.png", "picture.png/first.png", second, YOU)
            elif change == "put_back":
                await place.put_back(PROJECT, None, Kept("picture.png", first, len(PICTURE)), YOU, "undo")
            else:
                await place.remove(PROJECT, "picture.png", second, YOU)
            raise ZeroDivisionError
    async with database.transaction(user_id=user_id) as session:
        place = place_of(session, name)
        assert [each.path for each in await place.files(PROJECT, {"picture.png": second})] == ["picture.png"]
        assert await _read(place, "picture.png") == b"\0second"
        # Taken back, it still holds the words of who made it
        assert (await place.versions(PROJECT, "picture.png"))[0].made.untrusted is JESS.untrusted


@pytest.mark.parametrize("name", sorted(PLACES))
async def test_a_file_that_looks_like_another_has_none_of_its_versions(session: AsyncSession, name: str) -> None:
    place, other, plan = place_of(session, name), OTHER, b"Sand the hull\nPaint it\nLet it dry\nLaunch it\n"
    theirs = await _save(session, place, "plan.md", plan)
    for path, content in (("plan.md", plan + b"Sail\n"), ("copy.md", plan)):
        new = await staged(session, content)
        mine = await place.save(other, path, new, None, YOU)
        assert [each.id for each in await place.versions(other, path)] == [mine.version]
        with pytest.raises(NoSuchProjectFileError):
            await place.read(other, path, theirs)


@pytest.mark.parametrize("name", sorted(PLACES))
async def test_a_file_renamed_under_its_own_name_and_back_keeps_its_versions(session: AsyncSession, name: str) -> None:
    place = place_of(session, name)
    first = await _save(session, place, "notes", PICTURE)
    under = await place.rename(PROJECT, "notes", "notes/first", first, YOU)
    back = await place.rename(PROJECT, "notes/first", "notes", under.version, YOU)
    assert [each.id for each in await place.versions(PROJECT, "notes")] == [back.version, under.version, first]
    assert await _read(place, "notes", under.version) == PICTURE


def _git(session: AsyncSession, *args: str) -> bytes:
    command = ["git", "-C", str(data_root(session)), *args]
    return subprocess.run(command, check=True, capture_output=True).stdout  # noqa: S603


async def test_git_holds_a_text_itself_and_a_pointer_to_a_picture(session: AsyncSession) -> None:
    place = InJess(session)
    for path, content in (("plan.md", b"# The plan\n"), ("picture.png", PICTURE)):
        await _save(session, place, path, content)

    assert _git(session, "show", f"HEAD:files/{PROJECT}/plan.md") == b"# The plan\n"
    sha256 = hashlib.sha256(PICTURE).hexdigest()
    pointer = _git(session, "show", f"HEAD:files/{PROJECT}/picture.png")
    assert f"oid sha256:{sha256}\n".encode() in pointer
    # A pointer that comes as a file would have another file read in its place
    with pytest.raises(BadPathError):
        await _save(session, place, "other.png", pointer)


async def test_a_full_disk_fails_the_save_and_leaves_the_last_version_whole(
    session: AsyncSession, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    place = InJess(session)
    first = await _save(session, place, "picture.png", PICTURE)
    # So that git doesn't read it again before the save
    os.utime((data_root(session) or Path()) / "files" / str(PROJECT) / "picture.png", (1, 1))
    await place.files(PROJECT)
    with monkeypatch.context() as full:
        program = tmp_path / "full disk" / "git-lfs"
        program.parent.mkdir()
        program.write_text("#!/bin/sh\necho 'write objects/ab: no space left on device' >&2\nexit 2\n")
        program.chmod(0o755)
        full.setenv("PATH", f"{program.parent}{os.pathsep}{os.environ['PATH']}")
        with pytest.raises(DiskFullError):
            await _save(session, place, "picture.png", b"\0larger", first)
        assert await _read(place, "picture.png") == PICTURE

    assert [each.version for each in await place.files(PROJECT, {"picture.png": first})] == [first]
    assert await _save(session, place, "picture.png", b"\0larger", first) != first
    left = (data_root(session) or Path()) / ".git" / "jess.files"
    assert list(left.iterdir()) == []


@pytest.mark.parametrize(
    "path",
    [
        *("", "/etc/passwd", "../other/plan.md", "a/../../plan.md", "a//b", "./a", "a\\..\\b", "a\0b", "a\nb"),
        *(".gitattributes", "a/.GIT/config", "a" * 300, " a"),
    ],
)
def test_a_path_that_leaves_the_folder_or_is_git_s_is_refused(path: str) -> None:
    with pytest.raises(BadPathError):
        checked_path(path)


async def test_no_link_is_followed_out_of_the_folder(session: AsyncSession, tmp_path: Path) -> None:
    outside = tmp_path / "yours"
    outside.mkdir()
    (outside / "secret.txt").write_text("yours")
    place = InJess(session)
    await _save(session, place, "plan.md", b"plan")
    folder = (data_root(session) or Path()) / "files" / str(PROJECT)
    (folder / "linked").symlink_to(outside)
    (folder / "one.txt").symlink_to(outside / "secret.txt")

    for path in ("linked/secret.txt", "one.txt"):
        with pytest.raises(PathTakenError):
            await _read(place, path)
        with pytest.raises(PathTakenError):
            await _save(session, place, path, b"mine")
    assert [each.path for each in await place.files(PROJECT)] == ["plan.md"]
    assert (outside / "secret.txt").read_text() == "yours"
