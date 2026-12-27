"""Files you add (features §5b, tech §2.9): kept once, read as what they are, found by their words, and deleted."""

import hashlib
import os
import time
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import httpx2
import pytest

from jess.commands.models.prices import read_prices
from jess.commands.sources import keeping
from jess.commands.sources.passages import PASSAGE_LENGTH, passages
from jess.db.database import Database
from jess.settings import JessSettings
from tests.capture_desk import PNG, SHORT, Capturing
from tests.conftest import write_headers
from tests.fake_openrouter import LARGE, calls, listed
from tests.source_desk import NOTES, add, read, source_desk


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Capturing]:
    async with source_desk(settings, database, user_id, tmp_path, monkeypatch) as capturing:
        yield capturing


async def delete(desk: Capturing, source_id: str) -> httpx2.Response:
    return await desk.api.delete(f"/api/sources/{source_id}", headers=write_headers(str(uuid.uuid7())))


def stored(desk: Capturing, folder: str = "sources") -> set[str]:
    root = desk.settings.sources.root if folder == "sources" else desk.settings.backups.sources
    assert root is not None
    return {path.name for path in root.iterdir() if not path.name.startswith(".")} if root.exists() else set()


async def test_a_file_is_kept_once_read_and_deleted_with_its_file(desk: Capturing) -> None:
    source_id = await add(desk, NOTES)
    found = await read(desk, source_id)
    assert (found["state"], found["media_type"]) == ("ready", "text/plain")
    whole = NOTES.decode()
    assert [whole[each["start"] : each["end"]] for each in found["passages"]] == [whole]
    assert await add(desk, NOTES, "the same, renamed.txt") == source_id
    digest = hashlib.sha256(NOTES).hexdigest()
    assert stored(desk) == stored(desk, "copies") == {digest}

    assert (await delete(desk, source_id)).status_code == 200
    await desk.work()
    assert stored(desk) == set()
    assert (await desk.api.get(f"/api/sources/{source_id}")).status_code == 404
    assert (await desk.run("SELECT count(*) FROM source_segments")).scalar_one() == 0


async def test_a_file_is_read_as_what_it_is_whatever_its_name_says(desk: Capturing) -> None:
    async with desk.desk.database.transaction(user_id=desk.desk.user) as session:
        seeing = {"input_modalities": ["text", "image"], "output_modalities": ["text"]}
        desk.desk.outside.models = [listed(LARGE, "0.000004", "0.00002", architecture=seeing)]
        await read_prices(session, desk.desk.secrets)
    desk.desk.outside.answers = [calls("final_result", text="INVOICE 42")]
    picture = await add(desk, PNG, "report.pdf")
    page = await add(desk, b"<!doctype html><script>x()</script><p>Hello", "holiday.png")
    found = await read(desk, picture)
    assert (found["kind"], found["media_type"], found["passages"][0]["text"]) == ("photo", "image/png", "INVOICE 42")
    found = await read(desk, page)
    assert (found["media_type"], found["passages"][0]["text"].strip()) == ("text/html", "Hello")


async def test_a_recording_is_heard(desk: Capturing) -> None:
    desk.desk.outside.said = ["We meet in June"]
    found = await read(desk, await add(desk, SHORT, "lunch.wav"))
    assert (found["kind"], found["state"], found["passages"][0]["text"]) == ("recording", "ready", "We meet in June")


async def test_an_unknown_kind_is_kept_and_downloaded_unchanged_but_never_opened(desk: Capturing) -> None:
    content = b"\0\1\2<script>alert(1)</script>\xff"
    source_id = await add(desk, content, '../"été".html')
    found = await read(desk, source_id)
    assert (found["state"], found["failure"], found["passages"]) == ("unreadable", "unknown_kind", [])
    sent = await desk.api.get(f"/api/sources/{source_id}/file")
    assert sent.content == content
    assert sent.headers["content-type"] == "application/octet-stream"
    assert sent.headers["content-disposition"] == "attachment; filename*=UTF-8''%22%C3%A9t%C3%A9%22.html"
    assert sent.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in sent.headers["content-security-policy"]


async def test_a_file_over_the_limit_is_refused(desk: Capturing) -> None:
    sent = await desk.send(b"a" * (1024 * 1024 + 1), "text/plain", "file")
    assert (sent.status_code, sent.json()["error"], stored(desk)) == (413, "too_large", set())


async def test_what_cant_be_checked_for_orders_waits_then_is_read_once(desk: Capturing) -> None:
    desk.desk.outside.unchecked = True
    source_id = await add(desk, NOTES)
    found = await read(desk, source_id)
    assert found["state"] == "to_check"
    assert found["next_try_at"] is not None
    desk.desk.outside.unchecked = False
    tried = await desk.api.post(f"/api/sources/{source_id}/try", headers=write_headers(str(uuid.uuid7())))
    assert tried.status_code == 200
    assert (await read(desk, source_id))["state"] == "ready"


async def test_a_file_comes_back_from_its_copy_unless_that_one_rotted(desk: Capturing) -> None:
    """After going back to a time or a restore, the rows are of then, whatever files there are."""
    source_id = await add(desk, NOTES)
    await desk.work()
    root, copies = desk.settings.sources.root, desk.settings.backups.sources
    assert root is not None
    assert copies is not None
    digest = hashlib.sha256(NOTES).hexdigest()
    (root / digest).unlink()
    async with desk.desk.database.transaction(user_id=desk.desk.user) as session:
        assert await keeping.bring_back_missing(session) == 0
    assert (await desk.api.get(f"/api/sources/{source_id}/file")).content == NOTES
    # A copy that rotted is never taken for the file
    (root / digest).unlink()
    (copies / digest).write_bytes(b"rotten")
    async with desk.desk.database.transaction(user_id=desk.desk.user) as session:
        assert await keeping.bring_back_missing(session) == 1
        assert "missing" in (await keeping.back_up_files(session) or "")
    assert stored(desk) == set()
    assert (await desk.api.get(f"/api/sources/{source_id}/file")).json()["error"] == "file_missing"


async def back_up(desk: Capturing) -> str:
    async with desk.desk.database.transaction(user_id=desk.desk.user) as session:
        return await keeping.back_up_files(session) or ""


def age(path: Path, *, days: float) -> None:
    then = time.time() - days * 24 * 3600
    os.utime(path, (then, then))


async def test_a_lost_file_added_again_is_read(desk: Capturing) -> None:
    source_id = await add(desk, NOTES)
    root, digest = desk.settings.sources.root, hashlib.sha256(NOTES).hexdigest()
    assert root is not None
    (root / digest).unlink()
    assert (await read(desk, source_id))["failure"] == "file_missing"
    assert await add(desk, NOTES) == source_id
    found = await read(desk, source_id)
    assert (found["state"], found["failure"]) == ("ready", None)
    assert stored(desk) == stored(desk, "copies") == {digest}


async def test_the_night_says_which_files_are_in_no_backup(desk: Capturing) -> None:
    await add(desk, NOTES)
    await add(desk, b"Another file")
    root = desk.settings.sources.root
    assert root is not None
    (root / hashlib.sha256(NOTES).hexdigest()).write_bytes(b"rotten")
    (root / hashlib.sha256(b"Another file").hexdigest()).unlink()
    said = await back_up(desk)
    assert "1 of the files you added are damaged" in said
    assert "1 of the files you added are missing" in said
    assert stored(desk, "copies") == set()


async def test_a_copy_leaves_once_no_source_needed_it_for_15_days(desk: Capturing) -> None:
    source_id = await add(desk, NOTES)
    await desk.work()
    copies, digest = desk.settings.backups.sources, hashlib.sha256(NOTES).hexdigest()
    assert copies is not None
    mark = copies / f".{digest}.unused"
    # However old the copy is, the days count from when it was first unused
    age(copies / digest, days=100)
    await delete(desk, source_id)
    await desk.work()
    assert not await back_up(desk)
    age(mark, days=14.9)
    assert not await back_up(desk)
    assert stored(desk, "copies") == {digest}

    # Used again, then not: the days count from the start
    source_id = await add(desk, NOTES)
    assert not await back_up(desk)
    assert not mark.exists()
    await delete(desk, source_id)
    await desk.work()
    assert not await back_up(desk)
    assert stored(desk, "copies") == {digest}
    age(mark, days=15.1)
    assert not await back_up(desk)
    assert list(copies.iterdir()) == []


async def test_a_file_no_source_has_is_copied_then_leaves_once_no_upload_can_be_under_way(desk: Capturing) -> None:
    await add(desk, NOTES)
    root, used = desk.settings.sources.root, hashlib.sha256(NOTES).hexdigest()
    assert root is not None
    old, new = (hashlib.sha256(each).hexdigest() for each in (b"old", b"new"))
    (root / old).write_bytes(b"old")
    (root / new).write_bytes(b"new")
    age(root / old, days=1.1 / 24)
    age(root / new, days=0.9 / 24)
    age(root / used, days=100)
    assert not await back_up(desk)
    assert stored(desk) == {used, new}
    assert stored(desk, "copies") == {used, old}


def test_passages_span_the_text_they_quote() -> None:
    first = "A word. " * PASSAGE_LENGTH
    whole = f"{first}\n\nThe end"
    found = passages([("Page 1", first), ("Page 2", "The end")])
    assert all(whole[each.start : each.end] == each.text for each in found)
    assert max(len(each.text) for each in found) <= PASSAGE_LENGTH
    assert "".join(each.text for each in found if each.label == "Page 1") == first
    assert [each.text for each in found if each.label == "Page 2"] == ["The end"]
