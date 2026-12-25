"""`/api/captures`: what you add is stored once, whole, and is what it says (features §5, tech §1.16)."""

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.commands import Actor, undo
from jess.commands.captures import files
from jess.db.database import Database
from jess.settings import JessSettings
from tests.capture_desk import PNG, SHORT, Capturing, capture_desk
from tests.conftest import write_headers


@pytest.fixture
async def capturing(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Capturing]:
    async with capture_desk(settings, database, user_id, tmp_path, monkeypatch) as capturing:
        yield capturing


async def test_a_line_sent_three_times_two_at_once_is_one_candidate_with_what_was_said(capturing: Capturing) -> None:
    api, capture_id = capturing.api, str(uuid.uuid7())
    project = {"title": "House", "preset": "project", "space_id": capturing.space}
    project_id = (await api.post("/api/items", json=project, headers=write_headers())).json()["value"]["id"]
    label = await api.post("/api/labels", json={"name": "Home"}, headers=write_headers())
    label_id = label.json()["value"]["id"]
    said = {"project_id": project_id, "priority": "high", "label_ids": [label_id, str(uuid.uuid7())]}

    # The second with another key, as nothing but the id has to be the same
    body = {"id": capture_id, "text": "Buy paint", "source": "typed", **said}
    at_once = await asyncio.gather(
        capturing.line("Buy paint", capture_id, **said), api.post("/api/captures", json=body, headers=write_headers())
    )
    again = await capturing.line("Buy paint", capture_id, **said)

    answers = [each.json()["value"] for each in (*at_once, again)]
    assert answers[0] == answers[1] == answers[2]
    assert (answers[0]["state"], answers[0]["outside"], answers[0]["label_ids"]) == ("to_sort", False, [label_id])
    found = (await api.get("/api/items", params={"project_id": project_id})).json()["items"]
    (item,) = [each for each in found if each["title"] == "Buy paint"]
    assert (item["id"], item["state"], item["priority"]) == (answers[0]["item_id"], "candidate", "high")
    assert (item["parent_id"], item["space_id"]) == (project_id, capturing.space)


async def test_a_line_outlives_its_project_and_undo_takes_both_back(capturing: Capturing) -> None:
    gone = str(uuid.uuid7())
    added = (await capturing.line("Buy paint", project_id=gone, space_id=gone)).json()
    assert (added["value"]["project_id"], added["value"]["space_id"]) == (None, capturing.space)

    async with capturing.desk.database.transaction(user_id=capturing.desk.user) as session:
        await undo(session, uuid.UUID(added["change_set_id"]), actor=Actor.YOU)

    assert (await capturing.api.get("/api/captures")).json() == []
    assert (await capturing.api.get("/api/items")).json()["items"] == []


async def test_a_line_typed_before_any_space_exists_is_kept_without_an_item(capturing: Capturing) -> None:
    async with capturing.desk.database.transaction(user_id=capturing.desk.user) as session:
        made = await session.execute(text("SELECT id FROM change_sets WHERE command = 'spaces.create'"))
        await undo(session, made.scalar_one(), actor=Actor.YOU)

    added = await capturing.line("Buy paint", space_id=None, priority="high")

    assert added.status_code == 200, added.text
    (kept,) = (await capturing.api.get("/api/captures")).json()
    assert (kept["text"], kept["state"], kept["priority"]) == ("Buy paint", "to_sort", "high")
    assert (kept["space_id"], kept["item_id"]) == (None, None)


@pytest.mark.parametrize(
    ("words", "source", "outside"),
    [("Buy paint\nCall Ada", "typed", False), ("Buy paint", "pasted", True), ("Buy paint", "shared", True)],
)
async def test_a_long_text_or_one_from_outside_waits_whole_to_be_sorted(
    capturing: Capturing, words: str, source: str, *, outside: bool
) -> None:
    capture = (await capturing.line(words, source=source)).json()["value"]
    assert (capture["text"], capture["outside"], capture["item_id"]) == (words, outside, None)
    assert (await capturing.api.get("/api/items")).json()["items"] == []


async def test_a_text_to_read_first_waits_for_yours(capturing: Capturing) -> None:
    capture_id = await capturing.record(read_first=True)
    path = f"/api/captures/{capture_id}/text"
    early = await capturing.api.put(path, json={"text": "Too early"}, headers=write_headers())
    assert (early.status_code, early.json()["error"]) == (409, "not_to_read")
    await capturing.work()
    assert (await capturing.read(capture_id))["state"] == "to_read"

    sent = await capturing.api.put(path, json={"text": "Call Ada."}, headers=write_headers())
    assert (sent.json()["value"]["state"], sent.json()["value"]["text"]) == ("to_sort", "Call Ada.")


async def test_deleting_takes_the_file_and_what_a_failed_upload_left(capturing: Capturing) -> None:
    deleted, kept = await capturing.record(), (await capturing.send(PNG, "image/png", "picture")).json()["value"]
    assert (kept["state"], kept["outside"]) == ("to_sort", True)
    left = capturing.folder / f"{uuid.uuid7()}.part"
    left.write_bytes(b"half")
    os.utime(left, (0, 0))

    answer = await capturing.api.delete(f"/api/captures/{deleted}", headers=write_headers())
    assert answer.status_code == 200
    await capturing.work()

    assert await capturing.kept() == [kept["id"]]
    assert capturing.desk.outside.heard == []
    line = (await capturing.line("Buy paint")).json()["value"]["id"]
    refused = await capturing.api.delete(f"/api/captures/{line}", headers=write_headers())
    assert (refused.status_code, refused.json()["error"]) == (409, "became_item")


@pytest.mark.parametrize(
    ("content", "media_type", "source", "status"),
    [
        (PNG, "audio/wav", "voice", 415),
        (SHORT, "image/png", "picture", 415),
        (b"<script>", "text/html", "shared", 415),
        (PNG, "image/png", "voice", 415),
        (PNG + b"\0" * files.MAX_PICTURE_BYTES, "image/png", "picture", 413),
        (SHORT + b"\0" * files.MAX_RECORDING_BYTES, "audio/wav", "voice", 413),
    ],
    ids=["not a recording", "not a picture", "neither", "a picture said", "a large picture", "a large recording"],
)
async def test_a_file_that_is_not_what_it_says_or_is_too_large_is_refused(
    capturing: Capturing, content: bytes, media_type: str, source: str, status: int
) -> None:
    refused = await capturing.send(content, media_type, source)
    assert (refused.status_code, refused.json()["error"]) == (status, {413: "too_large", 415: "wrong_type"}[status])
    assert (await capturing.kept(), (await capturing.api.get("/api/captures")).json()) == ([], [])
