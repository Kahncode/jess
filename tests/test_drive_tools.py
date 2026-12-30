"""Finding and reading files in Drive (features §18b, tech §5.1): what you chose, where it is, and nothing kept."""

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest

from jess.db.database import Database
from jess.settings import JessSettings
from jess.tools.executor import call_tool
from tests.agent_run import rows
from tests.drive_desk import DriveDesk, drive_desk
from tests.fake_google.drive_api import FOLDER
from tests.meeting_notes_desk import Noting

SHORTCUT = "application/vnd.google-apps.shortcut"
DOCUMENT = "application/vnd.google-apps.document"


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[DriveDesk]:
    async with drive_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


async def test_a_file_is_found_and_read_as_words_from_outside_and_its_text_is_in_no_table(desk: DriveDesk) -> None:
    async with desk.chat() as held:
        found = (await call_tool(held, "drive_find", {"words": "cabin"})).content
        (file,) = [each for each in found["files"] if not each["is_folder"]]
        assert (file["file"], file["link"]) == (desk.ref("plan"), "https://drive.google.com/file/d/plan/view")
        assert "Letter" not in str(found)

        read = await call_tool(held, "drive_read", {"file": file["file"]})
        assert "The cabin has a Zanzibar stove" in str(read.content)
        assert "<<outside " in str(read.content)
        used = await rows(held.record, "run_sources", held.id)
        (run,) = await desk.replies.mail.run("SELECT tainted FROM runs WHERE id = :id", id=held.id)
    assert ("file", "plan") in {(each["kind"], each["file_id"]) for each in used}
    assert run.tainted
    kept = await desk.tables()
    # What shows that the tables were read
    assert "drive_read" in kept
    assert "Zanzibar" not in kept


async def test_a_file_you_did_not_choose_is_refused_as_one_that_is_nowhere(desk: DriveDesk) -> None:
    desk.drive.put("way", "Way", kind=SHORTCUT, parents=("ski",), shortcutDetails={"targetId": "letter"})
    desk.drive.put("near", "Near", kind=SHORTCUT, parents=("ski",), shortcutDetails={"targetId": "plan"})
    refused = [await desk.call("drive_read", file=desk.ref(each)) for each in ("letter", "way", "nowhere")]
    assert [each.content["error"] for each in refused] == ["not_in_drive"] * 3
    assert refused[0].content == refused[1].content == refused[2].content

    assert "Zanzibar" in str((await desk.call("drive_read", file=desk.ref("near"))).content)


async def test_the_notes_of_a_meeting_are_found_by_its_event_and_their_neighbor_is_not(desk: DriveDesk) -> None:
    await desk.choose(sees="meet", write=False, folders=[])
    desk.drive.put("notes", "Notes", kind=DOCUMENT, content=b"Marta sends the offer", parents=("other",), byMeet=True)
    desk.drive.put("next", "Next", kind=DOCUMENT, content=b"Quetzal", parents=("other",), byMeet=True)
    await Noting(desk.replies.mail).meet("kickoff", attachments=[{"fileId": "notes", "title": "Notes"}])
    query = "SELECT id FROM calendar_events WHERE external_id = 'kickoff'"
    event = {"event_id": str((await desk.replies.mail.run(query)).scalar_one())}

    found = (await desk.call("drive_find", **event)).content["files"]
    assert [each["file"]["file_id"] for each in found] == ["notes"]
    read = await desk.call("drive_read", file=desk.ref("notes"), **event)
    assert "Marta sends the offer" in str(read.content)
    neighbor = await desk.call("drive_read", file=desk.ref("next"), **event)
    assert neighbor.content["error"] == "not_in_drive"


async def test_what_has_no_text_is_refused_in_words(desk: DriveDesk) -> None:
    desk.drive.put("photo", "Photo", kind="image/png", content=b"\x89PNG\r\n\x1a\n" + bytes(40), parents=("ski",))
    desk.drive.put("trips", "Trips", kind=FOLDER, parents=("ski",))
    for file_id in ("photo", "trips"):
        refused = await desk.call("drive_read", file=desk.ref(file_id))
        assert refused.content["error"] == "cant_read_file", refused.content


async def test_a_drive_that_does_not_answer_is_counted_and_said(desk: DriveDesk) -> None:
    desk.replies.mail.jess.google.switched_off.add("drive")
    found = await desk.call("drive_find", words="cabin")
    assert found.content == {"files": [], "drives_unanswered": 1}
