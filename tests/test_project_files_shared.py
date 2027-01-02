"""What others do with a project's files in Drive, and a run's answer to it (features §15, tech §1.3, §1.6, D193)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.runs.leases import HeldRun
from jess.db.database import Database
from jess.settings import JessSettings
from jess.tools.executor import call_tool
from tests.conftest import write_headers
from tests.drive_desk import DriveDesk, drive_desk
from tests.drive_place_desk import DrivePlace
from tests.mail_replies_desk import shown

DOCUMENT = "application/vnd.google-apps.document"
KIND = "connections.drive_permission"


class Shared(DrivePlace):
    desk: DriveDesk

    @asynccontextmanager
    async def chat(self, project: UUID) -> AsyncIterator[HeldRun]:
        """About the project, as you ask there."""
        async with self.desk.chat() as held:
            yield replace(held, item_id=project)

    async def tainted(self, held: HeldRun) -> bool:
        return (await self.rows("SELECT tainted FROM runs WHERE id = :id", id=held.id))[0]


@pytest.fixture
async def place(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Shared]:
    async with drive_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        mail = desk.replies.mail
        database.through = mail.jess.secrets
        place = Shared(mail.jess, database, user_id, str(mail.account))
        place.desk = desk
        yield place


async def _call(held: HeldRun, tool: str, **given: Any) -> dict[str, Any]:  # noqa: ANN401
    return (await call_tool(held, tool, given)).content


async def test_a_comment_reaches_the_next_run_and_its_answer_is_on_the_thread_once_you_say_yes(place: Shared) -> None:
    project = await place.in_drive("Hull")
    file = await place.add(project, "plan.md", b"Paint it red\n")
    there = place.named("plan.md")
    async with place.chat(project) as held:
        read = await _call(held, "project_files_read", file_id=str(file.id))
        assert (read["text"], read["comments"], read["changes"]) == ("Paint it red\n", [], None)

    there["shared"] = True
    thread = place.drive.comment(there["id"], "Which red?", quoted="red")
    place.drive.comment(there["id"], "Done with", resolved=True)
    async with place.chat(project) as held:
        read = await _call(held, "project_files_read", file_id=str(file.id))
        (comment,) = read["comments"]
        assert ("Which red?" in str(comment["text"]), "red" in str(comment["about"])) == (True, True)
        assert await place.tainted(held)
        answer = {"file_id": str(file.id), "comment_id": comment["comment_id"], "text": "RAL 3000"}
        assert (await _call(held, "project_files_answer", **answer))["state"] == "asked"
    assert thread["replies"] == []

    card = await place.desk.replies.card()
    assert "Which red?" in shown(card)["Comment"][0]
    assert await place.desk.replies.yes(card) == "done"
    assert [each["content"] for each in thread["replies"]] == ["RAL 3000"]


async def test_what_changed_in_drive_is_read_first_and_never_saved_over(place: Shared) -> None:
    project = await place.in_drive("Hull")
    file = await place.add(project, "plan.md", b"Sand it\nPaint it\n")
    there = place.named("plan.md")["id"]
    place.drive.write(there, b"Sand it twice\nPaint it\n")
    async with place.chat(project) as held:
        read = await _call(held, "project_files_read", file_id=str(file.id))
        assert ("-Sand it\n+Sand it twice" in read["changes"], read["untrusted"]) == (True, True)
        assert await place.tainted(held)

        # While the run works on it, alone, then where a save takes your yes
        save = {"project_id": str(project), "path": "plan.md", "text": "Mine", "from_version": read["version"]}
        place.drive.write(there, b"Yours\n")
        assert (await _call(held, "project_files_save", **save))["error"] == "old_version"
        place.named("plan.md")["shared"] = True
        assert (await _call(held, "project_files_save_asking", **save))["error"] == "old_version"

        save["from_version"] = (await _call(held, "project_files_read", file_id=str(file.id)))["version"]
        assert (await _call(held, "project_files_save", **save))["error"] == "asks_first"
        assert (await _call(held, "project_files_save_asking", **save))["state"] == "asked"
    place.drive.write(there, b"Yours again\n")
    card = await place.desk.replies.card()
    assert await place.desk.replies.yes(card) == "failed"
    assert place.drive.contents[there] == b"Yours again\n"


async def test_a_new_file_where_others_see_the_folder_is_made_once_you_say_yes(place: Shared) -> None:
    project = await place.in_drive("Hull")
    await place.add(project, "plan.md", b"Sand it")
    place.named("Hull")["shared"] = True
    new = {"project_id": str(project), "path": "costs.md", "text": "900 a day"}
    async with place.chat(project) as held:
        assert (await _call(held, "project_files_save", **new))["error"] == "asks_first"
        assert (await _call(held, "project_files_save_asking", **new))["state"] == "asked"
    assert await place.desk.replies.yes(await place.desk.replies.card()) == "done"
    assert place.named("costs.md")["parents"] == [place.named("Hull")["id"]]
    async with place.chat(project) as held:
        (listed,) = (await _call(held, "project_files_list"))["projects"]
        assert [each["made_by"] for each in listed["files"] if "costs.md" in str(each["path"])] == ["jess"]


async def test_what_jess_saves_once_you_say_yes_is_its_own_version(place: Shared) -> None:
    project = await place.in_drive("Hull")
    await place.add(project, "plan.md", b"Sand it")
    folder, mine = place.named("Hull")["id"], {"jess": str(place.user)}
    place.drive.put("notes", "Notes", kind=DOCUMENT, content=b"Sand it", parents=(folder,), appProperties=mine)
    for name in ("plan.md", "Notes"):
        place.named(name)["shared"] = True
        async with place.chat(project) as held:
            await _call(held, "project_files_list")
            (file,) = await place.rows("SELECT id FROM project_files WHERE path = :path", path=name)
            read = await _call(held, "project_files_read", file_id=str(file))
            save = {"project_id": str(project), "path": name, "text": "Paint it", "from_version": read["version"]}
            assert (await _call(held, "project_files_save_asking", **save))["state"] == "asked"
        assert await place.desk.replies.yes(await place.desk.replies.card()) == "done"
        async with place.chat(project) as held:
            read = await _call(held, "project_files_read", file_id=str(file))
            assert ("Paint it" in str(read["text"]), read["changes"]) == (True, None)
        made = "SELECT made_by || ' ' || untrusted FROM project_files WHERE id = :id"
        assert await place.rows(made, id=file) == ["jess true"], "the run had read the file"
        versions = (await place.jess.api.get(f"/api/project-files/{file}/versions")).json()
        assert versions[0]["made_by"] == "jess"


async def test_a_missing_permission_is_asked_for_with_a_card_until_it_is_given(place: Shared) -> None:
    project = await place.project("Hull")
    folder = {"project_id": str(project), "connection_id": place.connection, "folder": "ski"}
    pointed = await place.jess.api.put("/api/project-files/folder", headers=write_headers(), json=folder)
    assert pointed.is_success, pointed.text
    await place.desk.choose(sees="folders", write=False, folders=["ski"])
    new = {"project_id": str(project), "path": "new.md", "text": "New"}
    async with place.chat(project) as held:
        refused = await _call(held, "project_files_save", **new)
        assert (refused["error"], refused["permission"]) == ("drive_not_allowed", "drive_write")

    card = await place.desk.replies.card(KIND)
    assert "write in the folders you pick" in card["payload"]["title"]
    assert f"open={place.connection}&drive=true" in card["payload"]["line"]
    await place.desk.choose(sees="folders", write=True, folders=["ski"])
    assert await place.desk.replies.mail.cards(KIND) == []
    async with place.chat(project) as held:
        assert "version" in await _call(held, "project_files_save", **new)
