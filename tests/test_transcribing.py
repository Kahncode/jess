"""A recording becomes text, or says why not and is kept (tech §6.3)."""

import base64
import io
import logging
import os
import uuid
from collections.abc import AsyncIterator
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from structlog.testing import capture_logs

from jess.commands.captures import files, transcribing
from jess.commands.captures.sound import pieces
from jess.commands.captures.transcribing import transcribe
from jess.db.database import Database
from jess.db.events import START, read_after
from jess.jobs import defer
from jess.settings import JessSettings
from tests.capture_desk import SHORT, Capturing, capture_desk, recording
from tests.conftest import write_headers
from tests.fake_openrouter import KEY, WHISPERER


@pytest.fixture
async def capturing(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Capturing]:
    async with capture_desk(settings, database, user_id, tmp_path, monkeypatch) as capturing:
        # What follows, the sorting, has its own tests
        monkeypatch.setattr(transcribing, "queue_sorting", _nothing)
        yield capturing


async def _nothing(*_: object) -> None: ...


async def test_a_recording_becomes_text_and_goes_and_the_key_stays_in_secrets(
    capturing: Capturing, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    await capturing.desk.limit("0")  # you made it, so no limit stops it (D99)
    caplog.set_level(logging.DEBUG)
    with capture_logs() as events:
        capture_id = await capturing.record(space_id=capturing.space)
        assert await capturing.kept() == [capture_id]
        await capturing.work()

    capture = await capturing.read(capture_id)
    assert (capture["state"], capture["text"], capture["media_type"]) == ("to_sort", "Call the plumber.", None)
    assert await capturing.kept() == []
    (asked,) = capturing.desk.outside.heard
    assert (asked["model"], asked["provider"]) == (WHISPERER, {"zdr": True, "data_collection": "deny"})
    assert KEY not in repr(events) + caplog.text + "".join(capsys.readouterr()) + repr(os.environ)
    (entry,) = await capturing.desk.entries()
    assert (entry.model, entry.role, entry.typed) == (WHISPERER, "speech_to_text", True)
    assert (entry.reserved, entry.cost, entry.estimated) == (Decimal("0.00002"), Decimal("0.00002"), False)
    assert entry.space_id == uuid.UUID(capturing.space)
    async with capturing.desk.database.transaction(user_id=capturing.desk.user) as session:
        logged = await read_after(session, START)
    assert logged is not None
    assert len([each for each in logged if each.tables == ["captures"]]) == 2  # added, then its text


async def test_a_long_recording_comes_back_as_one_text_and_a_try_goes_on_where_the_last_ended(
    capturing: Capturing,
) -> None:
    outside = capturing.desk.outside
    outside.said = ["First,", 503]
    long = recording((100, 9000), (1, 0), (110, 9000), (1, 0), (40, 9000))
    capture_id = await capturing.record(long)
    await capturing.work()
    assert (await capturing.read(capture_id))["failure"] == "model_down"

    outside.said = ["second,", "third."]
    await capturing.api.post(f"/api/captures/{capture_id}/try", headers=write_headers())
    await capturing.work()

    assert (await capturing.read(capture_id))["text"] == "First, second, third."
    assert len(outside.heard) == 3


def test_the_pieces_are_the_whole_recording_cut_in_its_silences(tmp_path: Path) -> None:
    path = tmp_path / "a"
    whole = recording((100, 9000), (1, 0), (110, 9000), (1, 0), (40, 9000))
    path.write_bytes(whole)

    cut = list(pieces(path, "wav"))

    assert [seconds for _, seconds in cut] == pytest.approx([100.5, 111, 40.5], abs=0.5)
    assert b"".join(wav[44:] for wav, _ in cut) == whole[44:]


async def test_a_failure_says_why_keeps_the_recording_and_try_now_works_once_it_is_over(capturing: Capturing) -> None:
    capturing.desk.outside.said = [402]
    capture_id = await capturing.record()
    await capturing.work()

    failed = await capturing.read(capture_id)
    assert (failed["state"], failed["failure"]) == ("failed", "no_credit")
    assert "credit" in failed["why"]
    assert failed["next_try_at"] is not None
    assert await capturing.kept() == [capture_id]
    (entry,) = await capturing.desk.entries()
    assert entry.cost == 0

    capturing.desk.outside.said = ["Call the plumber."]
    tried = await capturing.api.post(f"/api/captures/{capture_id}/try", headers=write_headers())
    assert (tried.json()["value"]["state"], tried.json()["value"]["failure"]) == ("waiting", None)
    await capturing.work()
    assert (await capturing.read(capture_id))["text"] == "Call the plumber."
    assert await capturing.kept() == []


async def test_a_failure_goes_again_by_itself_once_its_time_has_come_and_not_before(capturing: Capturing) -> None:
    capturing.desk.outside.said = [503, "Call the plumber."]
    capture_id = await capturing.record()
    await capturing.work()
    async with capturing.desk.database.transaction(user_id=capturing.desk.user) as session:
        await defer(session, transcribe, capture_id=capture_id)
    await capturing.work()
    assert (await capturing.read(capture_id))["state"] == "failed"

    await capturing.run("UPDATE captures SET next_try_at = now()")
    await capturing.run("UPDATE procrastinate_jobs SET scheduled_at = now() WHERE status = 'todo'")
    await capturing.work()
    assert (await capturing.read(capture_id))["text"] == "Call the plumber."


async def test_a_job_cut_short_is_taken_over_only_once_its_time_is_over(capturing: Capturing) -> None:
    capture_id = await capturing.record()
    await capturing.run("UPDATE captures SET working_until = now() + interval '5 minutes'")
    await capturing.work()
    assert capturing.desk.outside.heard == []

    await capturing.run("UPDATE captures SET working_until = now()")
    await capturing.run("UPDATE procrastinate_jobs SET scheduled_at = now() WHERE status = 'todo'")
    await capturing.work()
    assert (await capturing.read(capture_id))["text"] == "Call the plumber."


async def test_what_no_retry_can_change_waits_for_you_and_a_shared_recording_keeps_to_the_limit(
    capturing: Capturing,
) -> None:
    broken = await capturing.record(b"RIFF\0\0\0\0WAVE" + b"noise" * 9)
    capturing.desk.outside.said = [""]
    silent = await capturing.record()
    await capturing.work()
    for capture_id, failure in ((broken, "unreadable_recording"), (silent, "nothing_heard")):
        capture = await capturing.read(capture_id)
        assert (capture["failure"], capture["next_try_at"]) == (failure, None)
    assert sorted(await capturing.kept()) == sorted([broken, silent])

    await capturing.desk.limit("0")
    shared = await capturing.record(source="shared")
    await capturing.work()
    assert (await capturing.read(shared))["failure"] == "over_limit"


def test_the_sound_of_what_browsers_record_is_read(tmp_path: Path) -> None:
    import av  # noqa: PLC0415 - to write what a browser would

    for kind, codec, reader in (("webm", "libopus", "matroska"), ("mp4", "aac", "mov")):
        path = tmp_path / kind
        with av.open(str(path), "w", format=kind) as out, av.open(io.BytesIO(SHORT), "r") as sound:
            stream = out.add_stream(codec, rate=48000)
            for frame in sound.decode(audio=0):
                out.mux(stream.encode(frame))  # pyright: ignore[reportAttributeAccessIssue, reportArgumentType]
            out.mux(stream.encode(None))  # pyright: ignore[reportAttributeAccessIssue]
        assert files.type_of(path.read_bytes(), f"audio/{kind};codecs=x").reader == reader
        assert sum(seconds for _, seconds in pieces(path, reader)) == pytest.approx(2, abs=0.1)
        assert base64.b64encode(next(pieces(path, reader))[0]).startswith(b"UklGR")
