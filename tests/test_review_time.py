"""The 30 minutes kept for the weekly review (features §10): in the Jess calendar, and yours to move."""

from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.planning.result import PlanResult
from jess.db.database import Database
from jess.settings import JessSettings
from tests.planning_desk import at, planning_desk
from tests.review_desk import ReviewDesk

HALF = timedelta(minutes=30)
FRIDAY = at(25, 16)


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[ReviewDesk]:
    async with planning_desk(settings, database, user_id, tmp_path) as plan:
        desk = await ReviewDesk.set_up(plan, monkeypatch)
        await desk.next_at(FRIDAY)
        await desk.keep_time()
        yield desk


def kept(desk: ReviewDesk) -> tuple[str, Any]:
    """The one event of the Jess calendar: its id, and what it says."""
    ((event_id, said),) = desk.plan.events().items()
    return event_id, said


async def due_at(desk: ReviewDesk) -> Any:  # noqa: ANN401
    query = "SELECT due_at FROM wakes w JOIN routines r ON r.id = w.routine_id WHERE r.name = :name"
    return (await desk.rows(query, name=desk.routine))[0]["due_at"]


async def test_the_planner_leaves_it_free(desk: ReviewDesk) -> None:
    assert kept(desk)[1] == ("Weekly review", FRIDAY, FRIDAY + HALF)
    await desk.plan.desk.copy.sync(desk.plan.now)
    for day in range(24, 28):
        # All the time of these days, but an hour and a half around the review
        desk.plan.busy(f"Fair {day}", at(day, 9), at(day, 15, 30) if day == 25 else at(day, 18))
    desk.plan.busy("Evening", at(25, 17), at(25, 18))
    await desk.plan.task("Quote", 60)
    await desk.plan.task("Call", 30)

    planned = await desk.plan.replan()

    assert isinstance(planned.result, PlanResult), planned.refusal
    blocks = await desk.plan.blocks()
    assert "Quote" not in blocks or blocks["Quote"][0] >= at(28, 0)
    assert all(end <= FRIDAY or start >= FRIDAY + HALF for start, end, _ in blocks.values())


async def test_moving_it_in_google_moves_the_review(desk: ReviewDesk) -> None:
    event_id, _ = kept(desk)
    desk.plan.move_in_google(event_id, at(26, 10), at(26, 11))
    await desk.keep_time()

    assert await due_at(desk) == at(26, 10)
    # That one alone, and it still plans the week after
    await desk.comes(at(26, 10))
    assert (await desk.read())["week"] == "2026-12-28"


async def test_a_time_the_review_cant_have_puts_the_event_back(desk: ReviewDesk) -> None:
    event_id, said = kept(desk)
    # In the past
    desk.plan.move_in_google(event_id, at(24, 8), at(24, 8, 30))
    await desk.keep_time()
    assert (kept(desk), await due_at(desk)) == ((event_id, said), FRIDAY)


async def test_deleted_it_isnt_written_again_for_that_review(desk: ReviewDesk) -> None:
    event_id, _ = kept(desk)
    desk.plan.desk.google.events.delete(desk.plan.desk.jess, event_id)
    await desk.keep_time()
    await desk.keep_time()
    assert (desk.plan.events(), await due_at(desk)) == ({}, FRIDAY)

    # The next one has its own
    await desk.next_at(FRIDAY + timedelta(weeks=1))
    await desk.keep_time()
    assert kept(desk)[1][1] == FRIDAY + timedelta(weeks=1)


@pytest.mark.parametrize("how", ["deleted", "undone"])
async def test_a_review_brought_back_has_no_time_when_you_took_it_away(desk: ReviewDesk, how: str) -> None:
    if how == "deleted":
        desk.plan.desk.google.events.delete(desk.plan.desk.jess, kept(desk)[0])
        await desk.keep_time()
    else:
        (written,) = await desk.rows("SELECT id AS change_set_id FROM change_sets WHERE summary LIKE 'Kept%16:00'")
        await desk.undo(written)
    # Skipped, the one after has its time; then the skip is undone
    after = FRIDAY + timedelta(weeks=1)
    await desk.next_at(after)
    await desk.keep_time()
    assert kept(desk)[1][1] == after
    await desk.next_at(FRIDAY)
    await desk.keep_time()
    assert (desk.plan.events(), await due_at(desk)) == ({}, FRIDAY)

    await desk.next_at(after)
    await desk.keep_time()
    assert kept(desk)[1][1] == after


async def test_it_follows_the_routine_and_undo_takes_it_away_for_good(desk: ReviewDesk) -> None:
    event_id, _ = kept(desk)
    await desk.next_at(FRIDAY + timedelta(hours=1))
    await desk.keep_time()
    assert kept(desk) == (event_id, ("Weekly review", at(25, 17), at(25, 17, 30)))

    (first,) = await desk.rows("SELECT id AS change_set_id FROM change_sets WHERE summary LIKE 'Kept%16:00'")
    (second,) = await desk.rows("SELECT id AS change_set_id FROM change_sets WHERE summary LIKE 'Kept%17:00'")
    await desk.undo(second)
    await desk.undo(first)
    assert desk.plan.events() == {}
    await desk.next_at(FRIDAY)
    await desk.keep_time()
    assert desk.plan.events() == {}


async def test_paused_it_keeps_no_time(desk: ReviewDesk) -> None:
    paused = await desk.plan.api.write(f"/api/automations/routines/{desk.routine}/pause", {"until": None})
    assert paused.status_code == 200, paused.text
    # What the pause changed queues the job
    assert await desk.rows("SELECT id FROM procrastinate_jobs WHERE task_name = 'reviews.keep_time'")
    await desk.keep_time()
    assert desk.plan.events() == {}
