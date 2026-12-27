"""The page "How you write" (features §14, D145): its parts, saved by you alone, in a file with its history."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import pytest
from httpx2 import AsyncClient

from jess.commands.people.views import Channel
from jess.commands.writing.page import (
    EVERYWHERE,
    PART_CAP,
    NewPart,
    UnreadablePageError,
    WritingPage,
    everywhere,
    new_part,
    read_content,
)
from jess.data_repo import DataRepo
from jess.db.database import Database
from jess.settings import DataSettings, JessSettings
from tests.brain_desk import data_folder, edit, log, ok, text_of
from tests.conftest import ScratchDatabase, write_headers
from tests.planning_desk import planning_desk
from tests.writing_desk import add_part, page, write

FILE = Path("writing") / "How you write.md"


@pytest.fixture
def data(tmp_path: Path) -> Path:
    return data_folder(tmp_path)


@pytest.fixture
def settings(migrated_database: ScratchDatabase, data: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data)})


@pytest.fixture
async def api(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[AsyncClient]:
    async with planning_desk(settings, database, user_id, tmp_path) as desk:
        yield desk.api.api


async def undo(api: AsyncClient, change_set_id: str) -> None:
    ok(await api.post(f"/api/activity/{change_set_id}/undo", headers=write_headers()))


async def say_everywhere(api: AsyncClient, text: str) -> Any:  # noqa: ANN401
    first = (await page(api))[0]
    return await write(api, "PUT", "/everywhere", text=text, base_version=first["version"])


def test_a_page_is_read_back_as_it_was_written() -> None:
    about = {"channel": Channel.LINKEDIN, "audience": 'old "friends" -->', "people": (uuid7(),)}
    part = new_part(NewPart(name="LinkedIn {1}", text="Two lines.\n\n## No emoji\nEver.", **about))
    written = WritingPage(everywhere=everywhere("Short."), parts=(part, new_part(NewPart(name="Empty"))))

    assert read_content(written.content()) == written
    assert read_content(written.content().replace(b"\n", b"\r\n")) == written
    # Typed by hand, with no part
    assert read_content(b"Answer first.\n").everywhere.text == "Answer first."


@pytest.mark.parametrize("content", [b'<!-- part: {"id": 1} -->\n## Clients\n\nFormal.\n', b"\xff"])
def test_a_page_that_makes_no_sense_is_refused_never_guessed_at(content: bytes) -> None:
    with pytest.raises(UnreadablePageError):
        read_content(content)


async def test_parts_are_saved_with_their_history_and_undone(api: AsyncClient, data: Path) -> None:
    ok(await say_everywhere(api, "Answers first."))
    part_id = await add_part(api, "Email to clients", "Formal.", channel="email", audience="clients")
    first, clients = await page(api)
    body = {"part": {"name": "Clients", "text": "Very formal."}, "base_version": clients["version"]}
    changed = ok(await write(api, "PUT", f"/parts/{part_id}", **body))

    assert first["id"] == str(EVERYWHERE)
    assert "Answers first." in text_of(data / FILE)
    assert "Very formal." in text_of(data / FILE)
    # The version it started from is no longer the part's
    stale = await write(api, "PUT", f"/parts/{part_id}", **body)
    assert (stale.status_code, stale.json()["error"]) == (409, "part_changed")
    assert stale.json()["current"]["text"] == "Very formal."

    await undo(api, changed["change_set_id"])
    assert (await page(api))[1] == clients
    history = ok(await api.get("/api/writing/history"))
    assert len(history) == 4
    assert history[0]["summary"].startswith("writing: Undid")
    removed = await api.delete(
        f"/api/writing/parts/{part_id}", params={"base_version": clients["version"]}, headers=write_headers()
    )
    assert [each["name"] for each in ok(removed)["value"]["parts"]] == ["Everywhere"]


async def test_a_part_over_its_cap_or_with_a_name_taken_is_refused(api: AsyncClient) -> None:
    await add_part(api, "Friends", "x" * PART_CAP)
    long = await write(api, "POST", "/parts", name="Clients", text="x" * (PART_CAP + 1))
    same = await write(api, "POST", "/parts", name="friends")
    nobody = await write(api, "POST", "/parts", name="Marta", people=[str(uuid7())])

    assert (long.status_code, long.json()["length"]) == (422, PART_CAP + 1)
    assert same.json()["error"] == "name_taken"
    assert nobody.json()["error"] == "person_not_found"
    assert len(await page(api)) == 2


async def test_what_you_changed_in_the_file_is_yours_and_kept(api: AsyncClient, data: Path) -> None:
    await add_part(api, "Friends", "No sign-off.")
    edit(data / FILE, text_of(data / FILE).replace("No sign-off.", "Just a dash."))
    done = ok(await say_everywhere(api, "Short."))

    assert [each["text"] for each in await page(api)] == ["Short.", "Just a dash."]
    assert "writing: outside edit" in log(data)
    await undo(api, done["change_set_id"])
    assert [each["text"] for each in await page(api)] == ["", "Just a dash."]


async def test_the_page_comes_back_from_the_data_folders_backup(api: AsyncClient, data: Path, tmp_path: Path) -> None:
    await add_part(api, "Friends", "No sign-off.")
    written = (data / FILE).read_bytes()
    DataRepo(data).write_bundle(tmp_path / "data.bundle")

    new = tmp_path / "new sérver"
    new.mkdir()
    DataRepo(new).restore(tmp_path / "data.bundle")
    assert (new / FILE).read_bytes() == written
