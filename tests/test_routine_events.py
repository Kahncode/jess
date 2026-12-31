"""A routine that starts on what happens (features §10): once for each event, after an outage too, and one run for several."""

from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import pytest

from jess.commands.routines.watching import watch_events
from jess.commands.runs.starting import claim_due_wakes
from jess.db.database import Database
from jess.settings import DataSettings, JessSettings
from tests.brain_desk import data_folder, ok
from tests.conftest import write_headers
from tests.items import item
from tests.mail_sorting_desk import ADA, MALLORY, sorting_mail
from tests.meeting_notes_desk import Noting
from tests.routine_desk import EVERY_DAY, GREETING, UP, built_in


@pytest.fixture
async def noting(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Noting]:
    kept = settings.model_copy(update={"data": DataSettings(root=data_folder(tmp_path))})
    async with sorting_mail(kept, database, user_id, tmp_path, monkeypatch) as desk:
        yield Noting(desk)


async def write(noting: Noting, method: str, path: str, body: Any = None) -> Any:  # noqa: ANN401
    headers = write_headers() | {"Idempotency-Key": str(uuid7())}
    return ok(await noting.desk.jess.api.request(method, f"/api{path}", json=body, headers=headers))


async def on(noting: Noting, *parts: dict[str, Any], **event: Any) -> dict[str, Any]:  # noqa: ANN401
    """A routine that starts on the event, tried once so that it is on."""
    schedule = {"kind": "when_happens", "event": event}
    body = {"name": "After it", "schedule": schedule, "parts": [*parts] or [built_in(GREETING)]}
    routine = (await write(noting, "POST", "/routines", body))["value"]
    await write(noting, "POST", f"/automations/routines/{routine['runs_as']}/run-now")
    await noting.desk.work()
    return routine


async def look(noting: Noting) -> None:
    """A pass of the worker's loop, and what it starts."""
    async with noting.desk.session() as session:
        await watch_events(session, noting.desk.now)
        await claim_due_wakes(session, noting.desk.now, UP)
    await noting.desk.work()


async def started(noting: Noting) -> list[list[str]]:
    """What started each run since it is on, in words."""
    query = """SELECT array_agg(e.row->>'text' ORDER BY e.id) AS texts FROM runs r
        LEFT JOIN routine_events e ON e.run_id = r.id WHERE r.trigger = 'wake' GROUP BY r.id ORDER BY r.id"""
    return [each.texts for each in await noting.desk.run(query)]


async def test_a_meeting_that_ended_while_jess_was_down_starts_it_once(noting: Noting) -> None:
    await on(noting, on="meeting_ended", who="example.com")
    await noting.meet("Kick-off", with_=("ada@example.com",), hour=9)
    await noting.meet("Review", with_=("ada@example.com",), hour=10)
    await noting.meet("Someone else", with_=("tom@example.net",), hour=9)
    await noting.meet("Alone", hour=9)
    await noting.meet("Later", with_=("ada@example.com",), hour=15)
    # Down for days
    noting.desk.now += timedelta(hours=2)
    await look(noting)
    assert await started(noting) == [["Kick-off", "Review"]]
    await look(noting)
    assert len(await started(noting)) == 1

    noting.desk.now += timedelta(hours=3)
    await look(noting)  # its calendar wasn't read since it ended: it may have been made longer
    assert len(await started(noting)) == 1
    await noting.sync()
    await look(noting)
    assert await started(noting) == [["Kick-off", "Review"], ["Later"]]


async def test_new_mail_from_someone_or_in_a_project_starts_it(noting: Noting) -> None:
    desk = noting.desk
    ada = await write(noting, "POST", "/people", {"name": "Ada"})
    address = {"channel": "email", "address": "ada@example.com"}
    await write(noting, "POST", f"/people/{ada['value']['id']}/addresses", address)
    async with desk.session() as session:
        project = await item(session, "The move", space_id=desk.jess.space, preset="project")
    await write(noting, "PUT", f"/items/{project.id}/people", {"person_ids": [ada["value"]["id"]]})
    await on(noting, on="new_mail", project_id=str(project.id))
    await desk.receive("The keys", sender=ADA)
    await desk.receive("Win a prize", sender=MALLORY)
    await look(noting)
    assert await started(noting) == [["Ada Example: The keys"]]


async def test_a_pause_catches_nothing_up(noting: Noting) -> None:
    routine = await on(noting, on="new_mail")
    await look(noting)
    await write(noting, "POST", f"/automations/routines/{routine['runs_as']}/pause", {})
    await noting.desk.receive("While paused")
    await look(noting)
    await write(noting, "POST", f"/automations/routines/{routine['runs_as']}/resume")
    await look(noting)
    assert await started(noting) == []
    noting.desk.now += timedelta(hours=2)
    await noting.desk.receive("After it")
    await look(noting)
    assert await started(noting) == [["Ada Example: After it"]]


async def test_a_condition_starts_it_each_time_it_comes_true(noting: Noting) -> None:
    desk = noting.desk
    async with desk.session() as session:
        task = await item(session, "Book the room", space_id=desk.jess.space)
    await on(noting, on="condition", condition={"kind": "items.status", "item_id": str(task.id), "status": "done"})
    await look(noting)
    assert await started(noting) == []
    for times in (1, 2):
        done = await write(noting, "POST", f"/items/{task.id}/complete", {})
        await look(noting)
        await look(noting)
        assert await started(noting) == [["Book the room is done"]] * times
        await write(noting, "POST", f"/activity/{done['change_set_id']}/undo")
        await look(noting)


async def test_a_file_you_added_starts_it_and_is_gone_through(noting: Noting) -> None:
    await on(noting, {"part": {"type": "built_in", "kind": "documents.go_through"}}, on="file_added")
    await noting.desk.run(
        """INSERT INTO sources (id, user_id, sha256, name, media_type, size_bytes, state)
        SELECT uuidv7(), id, repeat('a', 64), 'offer.pdf', 'application/pdf', 1, 'ready' FROM users"""
    )
    await look(noting)
    assert await started(noting) == [["offer.pdf"]]
    assert (await noting.desk.run("SELECT count(*) FROM source_reviews")).scalar_one() == 1


async def test_new_mail_is_gone_through_once(noting: Noting) -> None:
    going = {"part": {"type": "built_in", "kind": "mail.go_through"}}
    await noting.desk.receive("Before", at=noting.desk.now - timedelta(days=3))
    await on(noting, going, on="new_mail")
    await noting.desk.receive("The plan")
    await noting.desk.receive("Our newsletter", headers={"List-Unsubscribe": "<https://example.com>"})
    await look(noting)
    names = "SELECT s.name FROM source_reviews r JOIN sources s ON s.id = r.source_id ORDER BY s.id"
    # Its try took the last there was, and the newsletter starts nothing
    assert [each.name for each in await noting.desk.run(names)] == ["Before", "The plan"]


async def just_now(noting: Noting) -> datetime:
    """By the clock that says from when a routine looks."""
    return (await noting.desk.run("SELECT clock_timestamp()")).scalar_one()


async def test_one_changed_to_an_event_starts_on_nothing_before_the_change(noting: Noting) -> None:
    routine = await on(noting, on="new_mail")
    parts = [{key: each[key] for key in ("id", "is_on", "part")} for each in routine["parts"]]
    schedules = (EVERY_DAY, routine["schedule"])

    async def change(schedule: dict[str, Any]) -> None:
        body = {"name": "After it", "schedule": schedule, "parts": parts}
        await write(noting, "PUT", f"/routines/{routine['id']}", body)

    for schedule in schedules:
        await noting.desk.receive("Before the change", at=await just_now(noting))
        await change(schedule)
        await look(noting)
    assert await started(noting) == []
    await noting.desk.receive("After it")
    await look(noting)
    assert await started(noting) == [["Ada Example: After it"]]


async def test_one_removed_and_brought_back_never_starts_twice_on_the_same_event(noting: Noting) -> None:
    routine = await on(noting, on="new_mail")
    await noting.desk.receive("The keys", at=await just_now(noting))
    await look(noting)
    assert await started(noting) == [["Ada Example: The keys"]]
    removed = await write(noting, "DELETE", f"/routines/{routine['id']}")
    await write(noting, "POST", f"/activity/{removed['change_set_id']}/undo")
    await look(noting)
    # What started the first run went with the routine
    assert len(await started(noting)) == 1


async def test_at_a_time_it_goes_through_what_was_read_since_it_last_ran(noting: Noting) -> None:
    going = [{"part": {"type": "built_in", "kind": kind}} for kind in ("mail.go_through", "documents.go_through")]
    body = {"name": "Evening", "schedule": EVERY_DAY, "parts": going}
    routine = (await write(noting, "POST", "/routines", body))["value"]
    run_now = f"/automations/routines/{routine['runs_as']}/run-now"
    await write(noting, "POST", run_now)
    await noting.desk.work()

    # Both came before that run, and were read after it
    await noting.desk.receive("Read late", at=noting.desk.now - timedelta(days=3))
    await noting.desk.run(
        """WITH added AS (INSERT INTO sources (id, user_id, sha256, name, media_type, size_bytes, state, created_at)
        SELECT uuidv7(), id, repeat('a', 64), 'offer.pdf', 'application/pdf', 1, 'ready', now() - interval '1 hour'
        FROM users RETURNING id, user_id)
        INSERT INTO source_reviews (source_id, user_id, state) SELECT id, user_id, 'done' FROM added"""
    )
    await write(noting, "POST", run_now)
    await look(noting)
    response = await noting.desk.jess.api.get(f"/api/routines/{routine['id']}/runs")
    last, first = ok(response)
    assert [each["rows"] for each in first["parts"]] == [[], []]
    assert [[row["text"] for row in each["rows"]] for each in last["parts"]] == [
        ["Ada Example: Read late"],
        ["offer.pdf"],
    ]
