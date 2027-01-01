"""What is in an app you connected, brought over (features §4b, tech §4.8), with no code for that app."""

import hashlib
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands.imports import reading as dump_reading
from jess.db.database import Database
from jess.settings import DataSettings, JessSettings
from tests.app_import_desk import AppImport, app_import_desk
from tests.brain_desk import data_folder
from tests.conftest import ScratchDatabase
from tests.invented_apps import PICTURE, READS_NOTES, READS_TASKS, TASKS_TEST, NoteApp, TaskApp

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="files are read on Linux only")
COLUMNS = {"title": "name", "due": "when"}
NO_TESTS = '"""Its tests."""\n'


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(
        update={"data": DataSettings(root=data_folder(tmp_path / "dätä of"))}
    )


@pytest.fixture
async def tasks(  # noqa: PLR0913, PLR0917 - what stands around it
    request: pytest.FixtureRequest,
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[AppImport]:
    real = getattr(request, "param", None) == "real"
    async with app_import_desk(settings, database, user_id, tmp_path, monkeypatch, TaskApp(), real_checks=real) as desk:
        desk.scripts = [(READS_TASKS, TASKS_TEST)]
        desk.parts = {("tasks.json",): "tasks"}
        desk.tables = {"tasks.json": COLUMNS}
        yield desk


@pytest.fixture
async def notes(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[AppImport]:
    async with app_import_desk(settings, database, user_id, tmp_path, monkeypatch, NoteApp()) as desk:
        desk.scripts = [(READS_NOTES, NO_TESTS)]
        desk.parts = {("notes/",): "notes"}
        yield desk


async def keep_all(desk: AppImport) -> None:
    while cards := await desk.cards():
        await desk.answer(cards[0])


def tidy(desk: AppImport) -> TaskApp:
    assert isinstance(desk.app, TaskApp)
    return desk.app


def pages(desk: AppImport) -> NoteApp:
    assert isinstance(desk.app, NoteApp)
    return desk.app


@pytest.mark.parametrize("tasks", ["real"], indirect=True)
async def test_an_app_of_tasks_comes_in_whole(tasks: AppImport) -> None:
    tidy(tasks).fill(300)
    import_id = await tasks.ask()
    row = await tasks.row(import_id)
    assert row["state"] == "ready", row
    count = "SELECT count(DISTINCT external_id) FROM import_pieces"
    assert (await tasks.importing.desk.run(count)).scalar_one() == 300
    assert row["counts"] == [{"kind": "tasks", "came": 300, "said": 300, "unread": 0}]
    assert "Tasks: 300, all of them" in (await tasks.said())[0]
    # You added no file: the chat never shows one as yours
    assert (await tasks.get(f"/api/imports/{import_id}"))["from_app"] is True
    # It was gone through by itself, up to the cards
    assert await tasks.cards()


async def test_an_app_of_notes_comes_in_whole_with_its_pictures_and_what_it_refused(notes: AppImport) -> None:
    app = pages(notes)
    app.fill(300)
    app.pictures["n-7"] = PICTURE
    app.locked = {"n-9"}
    import_id = await notes.ask()
    row = await notes.row(import_id)
    assert row["state"] == "ready", row
    assert {each["kind"]: each["came"] for each in row["counts"]} == {"notes": 299, "pictures": 1}
    assert row["unread"] == [{"kind": "notes", "id": "n-9", "why": "refused"}]
    assert "- Notes n-9: the app refused it" in (await notes.said())[0]
    # As the app gave it, byte for byte
    found = "SELECT external_id, sha256 FROM import_pieces WHERE path LIKE 'pictures/%'"
    (picture,) = (await notes.importing.desk.run(found)).all()
    assert (picture.external_id, picture.sha256) == ("n-7", hashlib.sha256(PICTURE).hexdigest())


async def test_stopped_halfway_it_goes_on_without_reading_all_again(tasks: AppImport) -> None:
    app = tidy(tasks)
    app.fill(300)

    def cut(_name: str, _given: dict[str, object]) -> None:
        if len(app.calls) == 2:
            app.refusals = ["Something broke here"]

    app.before = cut
    import_id = await tasks.ask()
    assert (await tasks.row(import_id))["state"] == "fetching"
    # You pause it, and nothing more is read, whatever the time. Then you go on
    assert (await tasks.go(import_id, "pause")).is_success
    before = len(app.calls)
    await tasks.wait_over()
    assert len(app.calls) == before
    app.calls.clear()
    app.before = lambda _name, _given: None
    assert (await tasks.go(import_id, "go_on")).is_success
    assert app.calls[0] == ("list_tasks", {"cursor": "100"})
    assert len(app.calls) == 2
    row = await tasks.row(import_id)
    assert (row["state"], row["counts"][0]["came"]) == ("ready", 300)


async def test_an_app_that_asks_for_time_is_left_alone_then_read_on(tasks: AppImport) -> None:
    app = tidy(tasks)
    app.fill(200)
    app.before = lambda _name, _given: app.refusals.extend(
        ["HTTP 429: too many requests"] if len(app.calls) > 1 else []
    )
    import_id = await tasks.ask()
    assert tasks.waited == [5, 10, 20]
    row = await tasks.row(import_id)
    assert (row["state"], row["stuck"], row["tries"]) == ("fetching", "app_busy", 0)
    app.before = lambda _name, _given: None
    app.refusals.clear()
    app.calls.clear()
    await tasks.look_after()
    assert app.calls == []  # it isn't time
    await tasks.wait_over()
    assert (await tasks.row(import_id))["state"] == "ready"
    assert app.calls[0] == ("list_tasks", {"cursor": "100"})


async def test_a_second_import_asks_only_about_what_changed(tasks: AppImport) -> None:
    app = tidy(tasks)
    app.fill(6)
    await tasks.ask()
    await keep_all(tasks)
    app.tasks[1003]["name"] = "Task number 3, by Friday"
    app.tasks[5000] = {"id": 5000, "name": "A new one", "when": "2027-05-01", "note": None}
    import_id = await tasks.ask()
    view = await tasks.importing.get(import_id)
    assert view["compared"] == {"same": 5, "changed": 1, "new": 1, "refused": 0}
    (card,) = await tasks.cards()
    assert len((await tasks.part(card))["things"]) == 2
    # The script of the first time read it again
    assert len(tasks.asked_to_write) == 1
    await keep_all(tasks)
    third = await tasks.ask()
    assert await tasks.cards() == []
    assert (await tasks.row(third))["going"] == "done"
    assert (await tasks.said())[-1] == "Nothing in Tidy is new since the last time."


async def test_a_script_that_stops_too_soon_is_mended_once_with_numbers_alone(tasks: AppImport) -> None:
    app = tidy(tasks)
    app.fill(200)
    first_page_only = READS_TASKS.replace('page["next_cursor"] or "end"', '"end"')
    tasks.scripts = [(first_page_only, NO_TESTS), (READS_TASKS, NO_TESTS)]
    import_id = await tasks.ask()
    assert "of 200 tasks, it kept 100" in tasks.asked_to_write[1]
    assert (await tasks.row(import_id))["counts"][0]["came"] == 200


async def test_what_never_comes_is_said(tasks: AppImport) -> None:
    tidy(tasks).fill(200)
    tasks.scripts = [(READS_TASKS.replace('page["next_cursor"] or "end"', '"end"'), NO_TESTS)]
    await tasks.ask()
    assert "Tasks: 100, the app says there are 200" in (await tasks.said())[0]


async def test_a_script_that_always_fails_waits_for_you(tasks: AppImport) -> None:
    tidy(tasks).fill(10)
    tasks.scripts = [(READS_TASKS.replace('page["tasks"]\n', 'page["things"]\n'), NO_TESTS)]
    import_id = await tasks.ask()
    row = await tasks.row(import_id)
    assert (row["paused"], row["stuck"], len(tasks.asked_to_write)) == (True, "no_script", 3)
    assert "It raised KeyError at this line: tasks = page[" in tasks.asked_to_write[1]
    assert "I couldn't write a script" in (await tasks.said())[0]


async def test_what_the_last_script_read_is_kept_when_the_app_counts_otherwise(tasks: AppImport) -> None:
    tidy(tasks).fill(10)
    fails = (READS_TASKS.replace('page["tasks"]\n', 'page["things"]\n'), NO_TESTS)
    tasks.scripts = [fails, fails, (READS_TASKS.replace('page["total"]', 'page["total"] + 1'), NO_TESTS)]
    row = await tasks.row(await tasks.ask())
    assert (row["state"], len(tasks.asked_to_write)) == ("ready", 3)
    assert row["counts"] == [{"kind": "tasks", "came": 10, "said": 11, "unread": 0}]


async def test_what_came_and_cant_be_gone_through_is_said(tasks: AppImport, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dump_reading, "MOST_PIECES", 5)
    tidy(tasks).fill(10)
    row = await tasks.row(await tasks.ask())
    assert row["state"] == "failed"
    assert "There is too much" in (await tasks.said())[-1]
