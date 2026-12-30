"""Changing files in Drive (features §18b, D184): what touches only you is done, what others see asks each time."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
import pytest

from jess.commands.effects.trust import AboveCeilingError
from jess.db.database import Database
from jess.settings import JessSettings
from jess.tools.executor import call_tool
from tests.drive_desk import DriveDesk, drive_desk
from tests.fake_google import FakeGoogle
from tests.mail_replies_desk import ADA, shown


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[DriveDesk]:
    async with drive_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


async def test_what_you_ask_for_in_a_chat_and_only_you_see_is_done_at_once(desk: DriveDesk) -> None:
    new = {"name": "Packing", "text": "Skis and boots", "kind": "text", "folder": desk.ref("ski")}
    made = await desk.call("drive_create", **new)
    assert made.content["state"] == "done", made.content
    (file,) = [each for each in desk.drive.files.values() if each["name"] == "Packing"]
    assert (file["parents"], desk.drive.contents[file["id"]].decode().strip()) == (["ski"], "Skis and boots")

    changed = await desk.call("drive_change", file=desk.ref(file["id"]), text="Skis alone")
    moved = await desk.call("drive_move", file=desk.ref(file["id"]), to=desk.ref("cabins"))
    assert (changed.content["state"], moved.content["state"]) == ("done", "done")
    assert desk.drive.contents[file["id"]].decode().strip() == "Skis alone"
    assert desk.drive.files[file["id"]]["parents"] == ["cabins"]


@pytest.mark.parametrize(
    ("tool", "action", "more"),
    [("drive_share", "drive.share", {"address": ADA}), ("drive_delete", "drive.delete", {})],
)
async def test_sharing_and_deleting_ask_each_time(
    desk: DriveDesk, tool: str, action: str, more: dict[str, Any]
) -> None:
    # Not even a rule can be made for it
    with pytest.raises(AboveCeilingError):
        await desk.replies.effects.allow(action=action, connection=desk.replies.connection)
    card = await desk.asked(tool, file=desk.ref("plan"), **more)
    assert card["payload"].get("tick") is None
    assert not desk.drive.shares
    assert not desk.drive.files["plan"]["trashed"]

    assert await desk.replies.yes(card) == "done"
    if tool == "drive_delete":
        assert desk.drive.files["plan"]["trashed"]
        desk.drive.put("plan", "Plan", parents=("ski",))
    else:
        assert [(each["emailAddress"], each["role"]) for each in desk.drive.shares] == [(ADA, "reader")]
    # A yes is for once
    await desk.asked(tool, file=desk.ref("plan"), **more)


async def test_what_others_would_see_asks_and_says_that_the_text_used_a_file(desk: DriveDesk) -> None:
    card = await desk.asked("drive_move", file=desk.ref("plan"), to=desk.ref("team"))
    assert shown(card)["Seen by"] == ["Others too: it is shared"]
    assert await desk.replies.yes(card) == "done"
    assert desk.drive.files["plan"]["parents"] == ["team"]

    desk.drive.put("costs", "Costs", content=b"900 a day", parents=("ski",))
    async with desk.chat() as held:
        await call_tool(held, "drive_read", {"file": desk.ref("costs")})
        new = {"name": "For the team", "text": "It is 900 a day", "folder": desk.ref("team")}
        assert (await call_tool(held, "drive_create", new)).content["state"] == "asked"
    assert "a file in your Drive" in (await desk.replies.card())["payload"]["warning"]


async def test_a_file_changed_since_your_yes_stays_as_it_is(desk: DriveDesk) -> None:
    card = await desk.asked("drive_delete", file=desk.ref("plan"))
    desk.drive.touch("plan")
    await desk.replies.yes(card)
    assert not desk.drive.files["plan"]["trashed"]


async def test_a_file_that_may_have_been_made_is_uncertain_and_never_made_twice(
    desk: DriveDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    answers = FakeGoogle.__call__

    def cut_off(google: FakeGoogle, request: httpx2.Request) -> httpx2.Response:
        answered = answers(google, request)
        if request.method == "POST" and request.url.path.startswith("/upload/"):
            message = "It took too long"
            raise httpx2.ReadTimeout(message, request=request)
        return answered

    monkeypatch.setattr(FakeGoogle, "__call__", cut_off)
    made = await desk.call("drive_create", name="Packing", text="Skis", kind="text")
    assert made.content["state"] == "uncertain", made.content
    assert [each["name"] for each in desk.drive.files.values()].count("Packing") == 1
    assert len(await desk.replies.mail.cards("effects.uncertain")) == 1
