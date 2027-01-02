"""A project's files (features §15, tech §4.9): by the API, and moved between places."""

import asyncio
import hashlib
import tracemalloc
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from httpx2 import AsyncClient, Response
from starlette.types import Message

from jess.api.main import create_app
from jess.api.sessions import SESSION_COOKIE
from jess.commands import Actor, execute
from jess.commands.items.common import Preset
from jess.commands.project_files import rows as known_files
from jess.commands.project_files.commands import SaveProjectFile, staged
from jess.commands.project_files.in_jess import InJess
from jess.commands.project_files.moving import MoveProjectFiles
from jess.commands.project_files.places import PLACES, Made, PlaceFailedError
from jess.commands.project_files.reading import ProjectFileView, open_project_file
from jess.data_files import OUTSIDE_EDIT, FilesRepo
from jess.data_repo import DataRepo
from jess.db.database import Database, data_root
from jess.settings import DataSettings, JessSettings
from jess.worker.main import run_worker
from tests.conftest import signed_in_token, write_headers
from tests.databases import ScratchDatabase
from tests.items import item, space

MB = 1024 * 1024
FILES = "/api/project-files"
PICTURE = b"\x89PNG\r\n\0 a hull, sanded"


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=tmp_path / "dätä of jess")})


@pytest.fixture
async def project(database: Database, user_id: UUID) -> UUID:
    return await _project(database, user_id, "Repaint the hull", "Boat")


async def _project(database: Database, user_id: UUID, title: str, space_name: str) -> UUID:
    async with database.transaction(user_id=user_id) as session:
        home = await space(session, space_name)
        return (await item(session, title, space_id=home, preset=Preset.PROJECT)).id


async def _send(api: AsyncClient, method: str, at: str, content: Any = None, **params: Any) -> Response:  # noqa: ANN401
    body = {"json": content} if isinstance(content, dict) else {"content": content}
    return await api.request(method, f"{FILES}{at}", params=params, headers=write_headers(), **body)


async def test_a_file_is_added_changed_and_undone_with_every_version_to_download(
    api: AsyncClient, project: UUID
) -> None:
    added = await _send(api, "POST", "", PICTURE, project_id=str(project), path="hull.png")
    file = added.json()["value"]
    assert (file["untrusted"], file["made_by"], file["size_bytes"]) == (True, "you", len(PICTURE))
    at = f"/{file['id']}"
    saved = await _send(api, "PUT", f"{at}/content", b"\0second", from_version=file["version"])
    old = await _send(api, "PUT", f"{at}/content", b"\0mine", from_version=file["version"])
    assert (old.status_code, old.json()["current"]) == (409, saved.json()["value"]["version"])

    async def content(version: str | None = None) -> bytes:
        params = {} if version is None else {"version": version}
        return (await api.get(f"{FILES}{at}/content", params=params)).content

    assert (await content(), await content(file["version"])) == (b"\0second", PICTURE)
    undo = f"/api/activity/{saved.json()['change_set_id']}/undo"
    assert (await api.post(undo, headers=write_headers())).is_success
    assert await content() == PICTURE
    (kept,) = (await api.get(FILES, params={"project_id": str(project)})).json()["files"]
    assert kept["version"] == file["version"]
    versions = (await api.get(f"{FILES}{at}/versions")).json()
    assert [each["id"] for each in versions if each["current"]] == [file["version"]]

    # What you wrote in Jess is your own words
    typed = await _send(api, "POST", "", b"Sand it", project_id=str(project), path="plan.md", typed=True)
    assert typed.json()["value"]["untrusted"] is False
    bad = await _send(api, "POST", "", b"x", project_id=str(project), path="../plan.md")
    assert (bad.status_code, bad.json()["error"]) == (422, "bad_path")


async def _stream(  # noqa: PLR0913 - a request's parts
    app: Any,  # noqa: ANN401
    token: str,
    method: str,
    path: str,
    *,
    query: str,
    size: int = 0,
) -> tuple[bytes, int, str]:
    """Call the API as a server does, piece by piece: the client of the tests holds a whole body."""
    headers = {**write_headers(), "Cookie": f"{SESSION_COOKIE}={token}", "Host": "jess.test"}
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "https",
        "path": path,
        "raw_path": path.encode(),
        "query_string": query.encode(),
        "root_path": "",
        "headers": [(name.lower().encode(), value.encode()) for name, value in headers.items()],
        "client": ("127.0.0.1", 1),
        "server": ("jess.test", 443),
    }
    left, start, came, digest, sent = size, b"", 0, hashlib.sha256(), False

    async def receive() -> Message:
        nonlocal left, sent
        if sent:
            # The client waits for its answer
            await asyncio.Event().wait()
        piece = min(left, MB)
        left -= piece
        sent = left == 0
        return {"type": "http.request", "body": b"\0" * piece, "more_body": left > 0}

    async def send(message: Message) -> None:
        nonlocal start, came
        body = message.get("body", b"")
        start = start or body[:2000]
        came += len(body)
        digest.update(body)

    await app(scope, receive, send)
    return start, came, digest.hexdigest()


async def test_a_file_of_200_mb_goes_both_ways_in_little_memory(
    settings: JessSettings, database: Database, user_id: UUID, project: UUID
) -> None:
    async with database.transaction(user_id=user_id) as session:
        token = await signed_in_token(session)
    app, size = create_app(settings), 200 * MB
    # Its routes are made at the first request
    await _stream(app, token, "GET", FILES, query=f"project_id={project}")

    # Git and git LFS are processes of their own: this counts what the API itself holds
    tracemalloc.start()
    answer, _, _ = await _stream(app, token, "POST", FILES, query=f"project_id={project}&path=film.mp4", size=size)
    file = ProjectFileView.model_validate_json(answer[answer.index(b'"value":') + 8 : -1])
    _, came, digest = await _stream(app, token, "GET", f"{FILES}/{file.id}/content", query=f"version={file.version}")

    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    await app.state.database.close()
    assert (file.size_bytes, came) == (size, size)
    assert digest == hashlib.sha256(bytes(size)).hexdigest()
    assert peak < 30 * MB


async def test_going_back_to_a_time_gives_the_file_as_it_was(tmp_path: Path) -> None:
    now = datetime(2026, 12, 1, 9, tzinfo=UTC)
    repo = FilesRepo(tmp_path / "dätä", lambda: now)
    path = repo.root / "files" / "hull" / "picture.png"
    path.parent.mkdir(parents=True)
    for content in (PICTURE, b"\0later"):
        path.write_bytes(content)
        repo.save()
        now += timedelta(hours=1)

    DataRepo(repo.root).go_back(datetime(2026, 12, 1, 9, 30, tzinfo=UTC))

    assert path.read_bytes() == PICTURE
    # The repository's own commits are versions too, made by someone the API knows
    assert [each.maker for each in repo.log("hull/picture.png")] == [OUTSIDE_EDIT] * 3


async def _add(database: Database, user_id: UUID, project: UUID, path: str, content: bytes, **made: Any) -> UUID:  # noqa: ANN401
    async with database.transaction(user_id=user_id) as session:
        new = SaveProjectFile(
            project_id=project,
            path=path,
            from_version=None,
            content=await staged(session, content),
            made=Made(**({"by": "you", "untrusted": True} | made)),
        )
        return (await execute(session, new, actor=Actor.YOU)).value.id


async def test_what_you_change_by_hand_is_recorded_as_yours_before_a_save(
    database: Database, user_id: UUID, project: UUID
) -> None:
    file_id = await _add(database, user_id, project, "plan.md", b"Sand it", untrusted=False)
    async with database.transaction(user_id=user_id) as session:
        folder = (data_root(session) or Path()) / "files" / str(project)
        before = (await known_files.find_row(session, file_id)).version
        (folder / "plan.md").write_text("Sand it twice")
        (folder / "new.txt").write_text("By hand")
        # Until then, it reads as the version that Jess knows
        held = await open_project_file(session, await known_files.find_row(session, file_id))
        assert held.file.read() == b"Sand it"
        await known_files.settle(session, project)
        new, plan = await known_files.rows_of(session, project)
        assert (new.path, plan.version != before, plan.untrusted) == ("new.txt", True, True)


async def test_an_undo_keeps_whose_words_the_version_holds(api: AsyncClient, project: UUID) -> None:
    async def save(content: bytes, was: str) -> dict[str, Any]:
        return (await _send(api, "PUT", f"{at}/content", content, from_version=was, typed=True)).json()

    added = await _send(api, "POST", "", b"Theirs", project_id=str(project), path="plan.md")
    at, first = f"/{added.json()['value']['id']}", added.json()["value"]["version"]
    saved = await save(b"More", first)
    await api.post(f"/api/activity/{saved['change_set_id']}/undo", headers=write_headers())
    undone = (await api.get(f"{FILES}{at}/versions")).json()[0]["id"]
    assert undone not in {first, saved["value"]["version"]}
    now = (await save(b"Again", first))["value"]["version"]

    back = await _send(api, "POST", f"{at}/bring-back", {"from_version": now, "version": undone})

    assert back.json()["value"]["untrusted"] is True


# Another place, on a data folder of its own, which the database takes once its check is gone
class _Elsewhere(InJess):
    name = "elsewhere"
    full = False

    def __init__(self, session: Any) -> None:  # noqa: ANN401
        super().__init__(session)
        self._repo = FilesRepo(self._repo.root.with_name("elsewhere"))

    async def save(self, project_id: UUID, path: str, content: Path, was: str | None, made: Made) -> Any:  # noqa: ANN401
        if self.full and path == "plan.md":
            raise PlaceFailedError(path)
        return await super().save(project_id, path, content, was, made)


@pytest.fixture
def elsewhere(migrated_database: ScratchDatabase, monkeypatch: pytest.MonkeyPatch) -> type[_Elsewhere]:
    with migrated_database.owner_connection() as owner:
        owner.execute("ALTER TABLE project_files DROP CONSTRAINT ck_project_files_place")
        owner.execute("ALTER TABLE file_places DROP CONSTRAINT ck_file_places_place")
    monkeypatch.setitem(PLACES, _Elsewhere.name, _Elsewhere)
    monkeypatch.setattr(_Elsewhere, "full", False)
    return _Elsewhere


async def test_files_move_all_or_none_and_leave_nothing_where_they_were(  # noqa: PLR0913, PLR0917 - what it stands on
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    project: UUID,
    elsewhere: type[_Elsewhere],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for path, content in (("hull.png", PICTURE), ("plan.md", b"Sand it")):
        await _add(database, user_id, project, path, content)
    move = MoveProjectFiles(project_id=project, to=elsewhere.name)

    async def there(place: type[InJess]) -> set[str]:
        async with database.transaction(user_id=user_id) as session:
            return {each.path for each in await place(session).files(project)}

    monkeypatch.setattr(elsewhere, "full", True)
    with pytest.raises(PlaceFailedError):
        async with database.transaction(user_id=user_id) as session:
            await execute(session, move, actor=Actor.YOU)
    assert (await there(InJess), await there(elsewhere)) == ({"hull.png", "plan.md"}, set())

    monkeypatch.setattr(elsewhere, "full", False)
    async with database.transaction(user_id=user_id) as session:
        assert (await execute(session, move, actor=Actor.YOU)).value.moved == 2
    await run_worker(settings, wait=False, install_signal_handlers=False)
    assert (await there(InJess), await there(elsewhere)) == (set(), {"hull.png", "plan.md"})
    async with database.transaction(user_id=user_id) as session:
        assert {each.place for each in await known_files.rows_of(session, project)} == {elsewhere.name}
