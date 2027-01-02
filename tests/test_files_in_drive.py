"""A project's files in Drive (features §15, tech §4.9, D221): moved both ways, never saved over, in a folder of yours."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from httpx2 import Response

from jess.commands import Actor, execute
from jess.commands.project_files.drive_listing import Listing
from jess.commands.project_files.moving import MovedFiles, MoveProjectFiles
from jess.commands.project_files.paths import checked_path
from jess.commands.project_files.places import CantKeepError, OldVersionError, PlaceFailedError, place_of
from jess.commands.project_files.reading import open_project_file
from jess.commands.project_files.rows import find_row, rows_of, settle
from jess.db.database import Database
from jess.providers.project_files import FileInFolder
from jess.settings import DataSettings, JessSettings
from jess.worker.main import run_worker
from tests.conftest import write_headers
from tests.databases import ScratchDatabase
from tests.drive_place_desk import DrivePlace, drive_place
from tests.fake_google.drive_api import FOLDER

FILES = "/api/project-files"
PICTURE = b"\x89PNG\r\n\0 a hull, sanded"
DOCUMENT = "application/vnd.google-apps.document"
VERSIONS = "SELECT version FROM project_files WHERE project_id = :id ORDER BY path"


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=tmp_path / "dätä of jess")})


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[DrivePlace]:
    async with drive_place(settings, database, user_id, tmp_path) as desk:
        yield desk


async def _move(desk: DrivePlace, project: UUID, to: str) -> MovedFiles:
    async with desk.database.transaction(user_id=desk.user) as session:
        return (await execute(session, MoveProjectFiles(project_id=project, to=to), actor=Actor.YOU)).value


async def _history(desk: DrivePlace, project: UUID, path: str) -> list[tuple[bytes, str, bool]]:
    """What each version holds and who made it, the oldest first."""
    async with desk.database.transaction(user_id=desk.user) as session:
        (row,) = [each for each in await rows_of(session, project) if each.path == path]
        place, found = place_of(session, row.place), []
        for each in reversed(await place.versions(project, path)):
            with (await place.read(project, path, each.id)).file as file:
                found.append((file.read(), each.made.by, each.made.untrusted))
        return found


async def test_files_go_to_drive_and_back_with_every_version_made_between(
    desk: DrivePlace, settings: JessSettings
) -> None:
    project = await desk.project("Hull")
    await desk.add(project, "hull/plan.md", b"Sand it")
    await desk.add(project, "film.mp4", bytes(10 * 1024 * 1024 + 1))
    await desk.add(project, "offer.md", b"900 a day")

    went = await _move(desk, project, "drive")
    assert (went.moved, [each.path for each in went.stay], went.history_in) == (2, ["film.mp4"], "jess")

    # What moved leaves where it was
    await run_worker(settings, wait=False, install_signal_handlers=False)
    (was,) = await desk.rows("SELECT version FROM project_files WHERE path = 'hull/plan.md'")
    await desk.save(project, "hull/plan.md", b"Sand it twice", was)
    there = desk.named("plan.md")
    desk.drive.write(there["id"], b"Sand it, says Sam")
    desk.drive.revisions[there["id"]].drop_old()
    desk.drive.put(
        "notes", "Notes", kind=DOCUMENT, parents=(desk.named("Hull")["id"],), appProperties={"jess": str(desk.user)}
    )
    desk.named("offer.md")["shared"] = True

    came = await _move(desk, project, "jess")
    assert (came.moved, {each.path for each in came.stay}, came.not_whole) == (1, {"Notes", "offer.md"}, [])
    there = await desk.rows("SELECT path FROM project_files WHERE place = 'drive'")
    assert set(there) == {"Notes", "offer.md"}, "what others see is still the project's, where it is"
    assert await _history(desk, project, "hull/plan.md") == [
        (b"Sand it", "jess", False),
        (b"Sand it", "jess", False),
        (b"Sand it twice", "jess", False),
        (b"Sand it, says Sam", "you", True),
    ]


async def test_what_changed_in_drive_meanwhile_is_never_saved_over(
    desk: DrivePlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = await desk.in_drive("Hull")
    file = await desk.add(project, "plan.md", b"Sand it")
    there = desk.named("plan.md")["id"]
    desk.drive.write(there, b"Paint it")
    with pytest.raises(OldVersionError):
        await desk.save(project, "plan.md", b"Mine", file.version)

    # Also in the moment between Jess's own look at it and the save: the vault looks again
    (now,) = await desk.rows("SELECT version FROM project_files WHERE path = 'plan.md'") or [None]
    from jess.providers.google.drive_projects import GoogleProjectFiles  # noqa: PLC0415 - what is slowed down

    saves = GoogleProjectFiles.save

    async def slowly(files: GoogleProjectFiles, file_id: str, was: str, content: bytes) -> Any:  # noqa: ANN401
        desk.drive.write(there, b"Paint it blue")
        return await saves(files, file_id, was, content)

    monkeypatch.setattr(GoogleProjectFiles, "save", slowly)
    async with desk.database.transaction(user_id=desk.user) as session:
        await settle(session, project)
    (now,) = await desk.rows("SELECT version FROM project_files WHERE path = 'plan.md'")
    with pytest.raises(OldVersionError):
        await desk.save(project, "plan.md", b"Mine", now)
    assert desk.drive.contents[there] == b"Paint it blue"


async def test_what_others_see_is_not_saved_by_itself(desk: DrivePlace) -> None:
    project = await desk.in_drive("Hull")
    file = await desk.add(project, "plan.md", b"Sand it")
    desk.named("plan.md")["shared"] = True
    with pytest.raises(CantKeepError):
        await desk.save(project, "plan.md", b"Our price is 900", file.version)
    assert desk.drive.contents[desk.named("plan.md")["id"]] == b"Sand it"


async def test_files_whose_folder_is_gone_are_never_taken_for_removed(desk: DrivePlace) -> None:
    project = await desk.in_drive("Hull")
    await desk.add(project, "plan.md", b"Sand it")
    desk.named("Hull")["trashed"] = True
    async with desk.database.transaction(user_id=desk.user) as session:
        with pytest.raises(PlaceFailedError):
            await settle(session, project)
    assert len(await desk.rows(VERSIONS, id=project)) == 1


async def test_names_that_no_path_may_have_are_still_read(desk: DrivePlace) -> None:
    project = await desk.in_drive("Hull")
    await desk.add(project, "plan.md", b"First")
    folder, mine = desk.named("Hull")["id"], {"jess": str(desk.user)}
    for file_id, name in (("same", "plan.md"), ("slash", "a/b.md"), ("up", ".."), ("git", ".gitattributes")):
        desk.drive.put(file_id, name, content=file_id.encode(), parents=(folder,), appProperties=mine)
    async with desk.database.transaction(user_id=desk.user) as session:
        await settle(session, project)
        rows = await rows_of(session, project)
        read = {}
        for row in rows:
            with (await open_project_file(session, await find_row(session, row.id))).file as file:
                read[row.path] = file.read()
    assert len(read) == 5
    assert (read["a_b.md"], read["_.."], read["_.gitattributes"]) == (b"slash", b"up", b"git")
    assert {read["plan.md"], *(each for path, each in read.items() if path.startswith("plan ("))} == {b"First", b"same"}


def test_a_name_that_a_path_may_have_is_listed_as_it_is() -> None:
    long = "船" * 75 + ".md"
    deep = ("a" * 200, "b" * 200)
    kept = {long: ((), long), f"{'a' * 200}/{'b' * 200}/{'c' * 98}": (deep, "c" * 98)}
    others = [
        ((), long),
        ((), "d" * 241),
        ((), "d" * 250),
        ((), f"e.{'f' * 238}"),
        ((), f"e.{'f' * 238}"),
        (deep, "g" * 99),
    ]
    at = datetime(2027, 1, 2, tzinfo=UTC)
    files = [
        FileInFolder(
            external_id=f"{number:02d}{'x' * 20}",
            name=name,
            within=within,
            kind="",
            link="",
            version="1",
            modified_at=at,
        )
        for number, (within, name) in enumerate([*kept.values(), *others])
    ]
    listed = {each.external_id[:2]: path for path, each in Listing(files).files.items()}
    assert len(listed) == len(files)
    assert [checked_path(path) for path in listed.values()] == list(listed.values())
    assert [listed["00"], listed["01"]] == list(kept)


async def _point(desk: DrivePlace, project: UUID, folder: str | None) -> Response:
    body = {"project_id": str(project), "connection_id": desk.connection, "folder": folder}
    return await desk.jess.api.put(f"{FILES}/folder", headers=write_headers(), json=body)


async def test_a_project_keeps_its_files_in_a_folder_of_yours_among_those_jess_sees(desk: DrivePlace) -> None:
    project = await desk.project("Hull")
    for folder in ("boat", "private"):
        desk.drive.put(folder, folder.title(), kind=FOLDER)
    desk.drive.put("plan", "plan.md", content=b"Yours", parents=("boat",))
    refused = await _point(desk, project, "boat")
    assert refused.status_code == 503, refused.text
    assert (refused.status_code, refused.json()["error"], refused.json()["permission"]) == (
        503,
        "drive_not_allowed",
        "drive_read",
    )

    await desk.let_see(sees="folders", write=False, folders=["boat"])
    assert (await _point(desk, project, "private")).status_code == 404
    assert (await _point(desk, project, "boat")).status_code == 200, "one it may see"
    with pytest.raises(PlaceFailedError) as missing:
        await desk.add(project, "new.md", b"New")
    assert missing.value.details()["permission"] == "drive_write"

    await desk.let_see(sees="folders", write=True, folders=["boat"])
    await desk.add(project, "new.md", b"New")
    assert desk.named("new.md")["parents"] == ["boat"]
    listed = (await desk.jess.api.get(FILES, params={"project_id": str(project)})).json()
    assert [(each["path"], each["untrusted"]) for each in listed["files"]] == [("new.md", False), ("plan.md", True)]
    assert listed["folder"]["yours"] is True
    # It couldn't take them away from there
    await desk.let_see(sees="folders", write=False, folders=["boat"])
    with pytest.raises(PlaceFailedError) as missing:
        await _move(desk, project, "jess")
    assert missing.value.details()["permission"] == "drive_write"
    assert (await _point(desk, project, None)).json()["error"] == "move_first"


async def test_drive_is_suggested_once_it_is_connected_until_you_choose(desk: DrivePlace) -> None:
    project = await desk.project("Hull")

    async def suggested() -> str | None:
        return (await desk.jess.api.get(FILES, params={"project_id": str(project)})).json()["suggested"]

    assert await suggested() == "drive"
    choice = {"project_id": str(project), "place": "jess"}
    await desk.jess.api.put(f"{FILES}/place", headers=write_headers(), json=choice)
    assert await suggested() is None


async def test_an_undo_brings_back_a_file_from_the_trash_of_drive(desk: DrivePlace) -> None:
    project = await desk.in_drive("Hull")
    file = await desk.add(project, "plan.md", b"Sand it")
    api = desk.jess.api
    removed = await api.delete(f"{FILES}/{file.id}", headers=write_headers(), params={"from_version": file.version})
    assert removed.is_success, removed.text
    assert desk.drive.files[file.version.partition(":")[0]]["trashed"]
    undone = await api.post(f"/api/activity/{removed.json()['change_set_id']}/undo", headers=write_headers())
    assert undone.is_success, undone.text
    assert not desk.named("plan.md")["trashed"]
    assert await desk.rows(VERSIONS, id=project) == [file.version]
