"""Between two replans (features §7; tech §3.6, D86): what happens by itself, and that nothing else does."""

import itertools
from collections.abc import AsyncIterator
from datetime import date, timedelta
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands.objectives.commands import ChooseForWeek
from jess.commands.planning.keeping import keep_up
from jess.commands.planning.moving import MoveBlock
from jess.commands.series import clock
from jess.db.database import Database
from jess.db.models import ChangeSet, PlannedBlock
from jess.jobs import defer_at
from jess.settings import JessSettings
from tests.calendar_copy import NOW
from tests.fake_calendar import ME
from tests.planning_desk import PlanningDesk, at, planning_desk

HOUR = timedelta(hours=1)
THIS_WEEK = date(2026, 12, 27)


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[PlanningDesk]:
    monkeypatch.setattr(clock, "now", lambda: NOW)
    async with planning_desk(settings, database, user_id, tmp_path) as desk:
        # A block that starts now would be under way
        desk.busy("Call", at(24, 11), at(24, 12))
        yield desk


async def lines(desk: PlanningDesk) -> list[ChangeSet]:
    """What moved or placed blocks without a yes, in Activity."""
    return [row for row in await desk.desk.rows(ChangeSet) if row.command == "plan.write" and row.actor == "jess"]


async def test_a_new_task_takes_free_time_once_and_moves_nothing(desk: PlanningDesk) -> None:
    await desk.task("Early", 60)
    # Before the first plan, there is none to keep up
    assert await desk.keep()
    assert await desk.blocks() == {}
    await desk.replan()
    before = await desk.blocks()

    quote = await desk.task("Quote", 60)
    await desk.run(ChooseForWeek(item_ids=(quote,), week=date(2026, 12, 21)))
    await desk.task("No length yet", None, due=THIS_WEEK)
    # Nothing says it is for this week (D111): they wait for the next replan
    await desk.task("No date", 60)
    await desk.task("In a month", 60, due=THIS_WEEK + timedelta(days=30))
    assert await desk.queued() == 1
    assert await desk.keep()

    after = await desk.blocks()
    assert after.keys() == {"Early", "Quote"}
    assert after["Early"] == before["Early"]
    assert await desk.matches()
    line = (await lines(desk))[-1]
    assert "Quote" in line.summary
    # Undone, it isn't placed again, and it waits for the next replan
    assert (await desk.desk.undo(line.id)).status_code == 200
    assert await desk.poll() == 0
    await desk.keep(daily=True)
    assert (await desk.blocks(), await desk.cards()) == (before, [])
    # Ready once it has a length
    await desk.change("No length yet", estimate_min=30)
    assert await desk.queued() == 1
    await desk.keep()
    assert (await desk.blocks()).keys() == {"Early", "No length yet"}


async def test_appointments_arriving_together_are_one_line_with_one_undo(desk: PlanningDesk) -> None:
    for number in range(5):
        await desk.task(f"Task {number}", 60)
    await desk.replan()
    before = await desk.blocks()
    starts_at, ends_at, _ = before["Task 0"]
    [pinned] = [each.id for each in await desk.desk.rows(PlannedBlock) if each.item_id == desk.ids["Task 0"]]
    event = (await desk.block("Task 0")).google_event_id
    calendar = (await desk.block("Task 0")).google_calendar_id
    move = MoveBlock(block_id=pinned, starts_at=starts_at, ends_at=ends_at, calendar_id=calendar, event_id=event)
    await desk.run(move)
    before = await desk.blocks()
    said = len(await lines(desk))
    for title, (start, end, _) in before.items():
        desk.busy(f"On {title}", start, end)
    assert await desk.poll() == 1

    assert await desk.keep()

    after = await desk.blocks()
    assert after["Task 0"] == before["Task 0"]
    others = before.keys() - {"Task 0"}
    assert all(after[each][0] != before[each][0] for each in others)
    taken = [(start, end) for start, end, _ in before.values()]
    spans = [(start, end) for title, (start, end, _) in after.items() if title in others]
    assert all(a[1] <= b[0] or b[1] <= a[0] for a, b in itertools.product(spans, taken))
    assert all(a[1] <= b[0] or b[1] <= a[0] for a, b in itertools.combinations(spans, 2))
    assert await desk.matches()
    made = (await lines(desk))[said:]
    assert len(made) == 1
    # The pinned one is told, in one card
    [card] = await desk.cards()
    assert "Task 0" in card["payload"]["title"]
    # Undone as one, and not done again
    assert (await desk.desk.undo(made[0].id)).status_code == 200
    assert await desk.blocks() == before
    assert await desk.poll() == 0
    await desk.keep()
    assert await desk.blocks() == before
    assert len(await desk.cards()) == 1


async def test_what_a_replan_moved_isnt_moved_again_once_you_undo_it(desk: PlanningDesk) -> None:
    await desk.task("Outline", 60)
    await desk.replan()
    before = await desk.blocks()
    start, end, _ = before["Outline"]
    desk.busy("Dentist", start, end)
    moved = await desk.replan()
    assert (await desk.blocks())["Outline"][0] != start

    assert moved.change_set_id is not None
    assert (await desk.desk.undo(moved.change_set_id)).status_code == 200
    await desk.poll()
    await desk.keep()

    assert await desk.blocks() == before


async def test_only_a_new_task_and_a_displaced_block_are_ever_planned_without_a_yes(desk: PlanningDesk) -> None:
    """The invariant of tech §3.6: over a week that fills up, with everything that could tempt it."""
    lengths = itertools.cycle((60, 120, 45, 240, 90))
    for number in range(6):
        await desk.task(f"Task {number}", next(lengths), splittable=number == 3)
    await desk.replan()
    for step in range(3):
        rows = {row.id: row for row in await desk.desk.rows(PlannedBlock)}
        future = sorted((row for row in rows.values() if row.starts_at > NOW), key=lambda row: row.starts_at)
        # An appointment on a block or two, and tasks that are urgent, due, too long, or have no length
        hit = future[step]
        assert hit.starts_at is not None
        desk.busy(f"Meeting {step}", hit.starts_at, hit.starts_at + HOUR)
        hit_too = {row.id for row in future if row.starts_at < hit.starts_at + HOUR and row.ends_at > hit.starts_at}
        more = {"priority": "urgent"} if step % 2 else {"due": date(2026, 12, 25 + step % 3)}
        new = await desk.task(f"New {step}", next(lengths) * (1 + step), **more)
        await desk.task(f"Unknown {step}", None)
        known = set(desk.ids.values()) - {new}

        assert await desk.keep(daily=step % 2 == 1)

        now = {row.id: row for row in await desk.desk.rows(PlannedBlock)}
        assert rows.keys() <= now.keys()
        assert not [row for key, row in now.items() if key not in rows and row.item_id in known]
        moved = {
            key for key, row in rows.items() if (now[key].starts_at, now[key].ends_at) != (row.starts_at, row.ends_at)
        }
        assert moved <= hit_too
        # Every check after finds nothing more to do by itself
        await desk.keep(daily=True)
        again = {row.id: (row.starts_at, row.ends_at) for row in await desk.desk.rows(PlannedBlock)}
        assert again == {key: (row.starts_at, row.ends_at) for key, row in now.items()}
        matters = [card["matter_key"] for card in await desk.cards()]
        assert len(matters) == len(set(matters))


@pytest.mark.parametrize("unread", ["calendar", "account"])
async def test_nothing_is_placed_or_moved_while_a_calendar_cant_be_read(desk: PlanningDesk, unread: str) -> None:
    await desk.task("Outline", 60)
    await desk.replan()
    before = await desk.blocks()
    start, end, _ = before["Outline"]
    desk.busy("Dentist", start, end)
    await desk.task("Quote", 60, due=THIS_WEEK)
    google = desk.desk.copy.jess.google
    google.writes.events.refuses[ME] = (403, {}) if unread == "calendar" else (503, {})
    google.writes.writes.clear()

    assert await desk.poll() == 0
    assert not await desk.keep(daily=True)

    assert (await desk.blocks(), google.writes.writes, await desk.cards()) == (before, [], [])
    # Once it can be read again, nothing was forgotten
    google.writes.events.refuses.clear()
    assert await desk.keep()
    after = await desk.blocks()
    assert after["Outline"][0] != start
    assert "Quote" in after


async def test_a_check_that_tries_again_later_holds_nothing_back(desk: PlanningDesk) -> None:
    await desk.replan()
    async with desk.work.transaction() as session:
        await defer_at(session, NOW + 5 * HOUR, keep_up, daily=True, tries=5)

    await desk.task("Quote", 60)
    await desk.task("Outline", 60)

    # The one that tries again, and one for both tasks
    assert await desk.queued() == 2
