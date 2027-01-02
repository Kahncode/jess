"""The tools on a project's files (tech §4.9): what a run reaches, and whose words it then has (D193)."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands import Actor, execute
from jess.commands.items.common import Preset
from jess.commands.project_files.commands import SaveProjectFile, staged
from jess.commands.project_files.places import Made
from jess.commands.runs.leases import HeldRun
from jess.db.database import Database
from jess.settings import JessSettings
from jess.tools.executor import call_tool
from tests.agent_run import rows
from tests.chat_desk import ChatDesk, chat_desk
from tests.code_desk import CodeDesk, code_desk
from tests.items import item, space


@pytest.fixture
async def chats(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[ChatDesk]:
    async with chat_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


@pytest.fixture
async def desk(
    settings: JessSettings, chats: ChatDesk, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[CodeDesk]:
    async with code_desk(settings, chats.work, chats.models.secrets, tmp_path, monkeypatch) as desk:
        yield desk


async def _project(desk: CodeDesk, title: str, space_id: UUID) -> UUID:
    async with desk.work.transaction() as session:
        return (await item(session, title, space_id=space_id, preset=Preset.PROJECT)).id


async def _add(desk: CodeDesk, project: UUID, path: str, content: bytes) -> str:
    async with desk.work.transaction() as session:
        content_at, made = await staged(session, content), Made("you", untrusted=True)
        new = SaveProjectFile(project_id=project, path=path, from_version=None, content=content_at, made=made)
        return str((await execute(session, new, actor=Actor.YOU)).value.id)


async def _paths(held: HeldRun) -> list[str]:
    listed = (await call_tool(held, "project_files_list", {})).content["projects"]
    return [str(file["path"]) for each in listed for file in each["files"]]


async def _refused(held: HeldRun, name: str, **given: Any) -> str:  # noqa: ANN401
    return (await call_tool(held, name, given)).content["error"]


async def test_a_run_reaches_only_the_files_of_its_own_project_or_space(desk: CodeDesk) -> None:
    async with desk.work.transaction() as session:
        boat, home = await space(session, "Boat"), await space(session, "Home")
    hull, sails, roof = [await _project(desk, *each) for each in (("Hull", boat), ("Sails", boat), ("Roof", home))]
    ids = {
        each: await _add(desk, each, f"{name}.md", b"x")
        for each, name in ((hull, "hull"), (sails, "sails"), (roof, "roof"))
    }
    async with desk.work.transaction() as session:
        task = (await item(session, "Sand it", parent_id=hull)).id
        loose = (await item(session, "Buy rope", space_id=boat)).id

    for about, reaches in ((task, {hull}), (loose, {hull, sails}), (None, set())):
        async with desk.run(about) as held:
            assert len(await _paths(held)) == len(reaches)
            for project, file_id in ids.items():
                read = await call_tool(held, "project_files_read", {"file_id": file_id})
                if project in reaches:
                    assert read.status == "done"
                    continue
                assert read.content["error"] == "not_found"
                assert await _refused(held, "project_files_take", file_id=file_id, task_path="a") == "not_found"
                new = {"project_id": str(project), "path": "new.md", "text": "x"}
                assert await _refused(held, "project_files_save", **new) == "not_found"


async def test_what_a_run_read_goes_with_what_it_saves(desk: CodeDesk) -> None:
    async with desk.work.transaction() as session:
        boat = await space(session, "Boat")
    hull = await _project(desk, "Hull", boat)
    plan = {"project_id": str(hull), "path": "plan.md"}
    async with desk.run(hull) as held:
        own = (await call_tool(held, "project_files_save", {**plan, "text": "Sand it"})).content
        read = (await call_tool(held, "project_files_read", {"file_id": own["file_id"]})).content
        assert (read["text"], read["version"], read["untrusted"]) == ("Sand it", own["version"], False)
        assert not await desk.tainted(held)

        picture = await _add(desk, hull, "hull.bin", b"\0\1")
        assert await _refused(held, "project_files_read", file_id=picture) == "not_text"
        taken = await call_tool(held, "project_files_take", {"file_id": picture, "task_path": "in/hull.bin"})
        assert await desk.tainted(held)
        ran = await desk.python(held, "b = open('in/hull.bin', 'rb').read(); open('out.bin', 'wb').write(b + b)")
        assert ran.status == "done"
        again = {"project_id": str(hull), "path": "hull.bin", "task_path": "out.bin"}
        old = await call_tool(held, "project_files_save", {**again, "from_version": own["version"]})
        # Never the version it has now: the run could then save over what it didn't read
        assert (old.content["error"], taken.content["version"] in str(old.content)) == ("old_version", False)
        saved = await call_tool(held, "project_files_save", {**again, "from_version": taken.content["version"]})
        assert (saved.status, saved.content["size_bytes"]) == ("done", 4)

        # Its own file holds someone else's words from now on, and it counts as read from the project
        await call_tool(held, "project_files_save", {**plan, "text": "Sand", "from_version": own["version"]})
        assert str(hull) in {str(each["item_id"]) for each in await rows(desk.work, "run_sources", held.id)}
    async with desk.run(hull) as other:
        await call_tool(other, "project_files_read", {"file_id": own["file_id"]})
        assert await desk.tainted(other)
