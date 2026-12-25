"""Blocks you move, in Jess or in Google, and the ways out of what didn't fit (features §7; tech §3.6, D84)."""

import itertools
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands.items.change import ChangeItem
from jess.commands.items.lifecycle import Complete, Drop
from jess.commands.planning.result import WhyRefused
from jess.commands.planning.runs import PlanRunStatus
from jess.commands.scheduling.kinds import NoGoRule, Strength
from jess.commands.scheduling.rules import AddRule
from jess.commands.series import clock
from jess.db.database import Database
from jess.db.models import ChangeSet, Item, PlannedBlock
from jess.settings import JessSettings
from tests.calendar_copy import NOW
from tests.planning_desk import PlanningDesk, at, planning_desk

HOUR = timedelta(hours=1)


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[PlanningDesk]:
    monkeypatch.setattr(clock, "now", lambda: NOW)
    async with planning_desk(settings, database, user_id, tmp_path) as desk:
        # A block that starts now would be under way
        desk.busy("Call", at(24, 11), at(24, 12))
        yield desk


async def test_a_block_moved_in_jess_stays_there_until_it_is_unpinned(desk: PlanningDesk) -> None:
    for title in ("Outline", "Quote"):
        await desk.task(title, 60)
    await desk.replan()
    before = desk.events()
    path = f"/api/blocks/{(await desk.block('Outline')).id}"
    # On what the week keeps free, too: it is your word
    to = {"starts_at": at(26, 20).isoformat(), "ends_at": at(26, 21, 30).isoformat()}

    moved = await desk.api.write(f"{path}/move", to)

    assert moved.status_code == 200, moved.text
    pinned = (at(26, 20), at(26, 21, 30), True)
    assert (await desk.blocks())["Outline"] == pinned
    assert desk.events().keys() == before.keys()
    assert await desk.matches()
    # Neither the move nor unpinning plans anything
    assert (await desk.replan()).change_set_id is None
    assert (await desk.blocks())["Outline"] == pinned
    assert (await desk.api.write(f"{path}/unpin")).status_code == 200
    assert (await desk.blocks())["Outline"] == (*pinned[:2], False)
    await desk.replan()
    assert (await desk.blocks())["Outline"][:2] != pinned[:2]
    assert await desk.matches()


async def test_a_move_is_undone_with_its_event(desk: PlanningDesk) -> None:
    await desk.task("Outline", 60)
    await desk.replan()
    blocks, events = await desk.blocks(), desk.events()
    to = {"starts_at": at(26, 14).isoformat(), "ends_at": at(26, 15).isoformat()}
    moved = await desk.api.write(f"/api/blocks/{(await desk.block('Outline')).id}/move", to)
    assert (await desk.desk.undo(UUID(moved.json()["change_set_id"]))).status_code == 200
    assert (await desk.blocks(), desk.events()) == (blocks, events)


async def test_a_block_moved_in_google_is_pinned_there_and_told_at_the_next_replan(desk: PlanningDesk) -> None:
    for title in ("Outline", "Quote"):
        await desk.task(title, 60)
    await desk.replan()
    block = await desk.block("Outline")
    assert block.google_event_id is not None
    assert block.starts_at is not None
    # Its end alone, then all of it
    for times in ((block.starts_at, block.starts_at + 2 * HOUR), (at(26, 13), at(26, 15))):
        desk.move_in_google(block.google_event_id, *times)
        await desk.sync()
        assert (await desk.blocks())["Outline"] == (*times, True)

    replanned = await desk.replan()

    assert replanned.result is not None
    [change] = replanned.result.changed_in_google
    assert change.was is not None
    assert change.now is not None
    assert (change.title, change.was.starts_at, change.now.starts_at) == ("Outline", block.starts_at, at(26, 13))
    assert (await desk.blocks())["Outline"] == (at(26, 13), at(26, 15), True)
    assert await desk.matches()
    # Told once
    again = await desk.replan()
    assert again.result is not None
    assert again.result.changed_in_google == ()


async def test_a_block_deleted_in_google_is_planned_at_another_time(desk: PlanningDesk) -> None:
    await desk.task("Outline", 60)
    await desk.replan()
    block = await desk.block("Outline")
    assert block.google_event_id is not None
    assert block.starts_at is not None
    assert block.ends_at is not None
    desk.desk.google.remove(desk.desk.jess, block.google_event_id)
    await desk.sync()
    assert await desk.blocks() == {}

    replanned = await desk.replan()

    assert replanned.result is not None
    assert [each.deleted for each in replanned.result.changed_in_google] == [True]
    starts_at, ends_at, pinned = (await desk.blocks())["Outline"]
    assert not pinned
    assert ends_at <= block.starts_at or starts_at >= block.ends_at
    assert await desk.matches()


async def no_go(desk: PlanningDesk, strength: Strength) -> UUID:
    """Nothing between 09:00 and 18:00: that is all of the window."""
    parameters = NoGoRule.model_validate({"starts": "09:00", "ends": "18:00"})
    return (await desk.run(AddRule(parameters=parameters, strength=strength))).id


async def allow(desk: PlanningDesk, rule_id: UUID, starts_at: str) -> UUID:
    body = {"item_id": str(desk.ids["Outline"]), "rule_id": str(rule_id), "starts_at": starts_at}
    asked = await desk.api.write("/api/plan/exceptions", body)
    assert asked.status_code == 202, asked.text
    return UUID(asked.json()["id"])


async def test_an_exception_places_the_task_at_the_time_shown(desk: PlanningDesk) -> None:
    await desk.task("Outline", 60)
    rule_id = await no_go(desk, Strength.ASK_FIRST)
    planned = await desk.replan()
    assert planned.result is not None
    [out] = planned.result.did_not_fit
    assert out.exception is not None
    assert (await desk.blocks(), out.exception.rule_id) == ({}, rule_id)

    allowed = await desk.carry_out(await allow(desk, rule_id, out.exception.starts_at.isoformat()))

    assert allowed.status is PlanRunStatus.PLANNED, allowed.refusal
    there = {"Outline": (out.exception.starts_at, out.exception.starts_at + HOUR, False)}
    assert await desk.blocks() == there
    assert (await desk.api.api.get("/api/plan")).json()["did_not_fit"] == []
    # Your yes is kept, and one undo takes it back with the block
    assert (await desk.replan()).change_set_id is None
    assert await desk.blocks() == there
    assert allowed.change_set_id is not None
    assert (await desk.desk.undo(allowed.change_set_id)).status_code == 200
    assert (await desk.blocks(), desk.events()) == ({}, {})
    await desk.replan()
    assert await desk.blocks() == {}


async def test_an_exception_whose_time_was_taken_says_so(desk: PlanningDesk) -> None:
    await desk.task("Outline", 60)
    rule_id = await no_go(desk, Strength.ASK_FIRST)
    planned = await desk.replan()
    assert planned.result is not None
    exception = planned.result.did_not_fit[0].exception
    assert exception is not None
    desk.busy("Meeting", exception.starts_at, exception.starts_at + HOUR)

    refused = await desk.carry_out(await allow(desk, rule_id, exception.starts_at.isoformat()))

    assert refused.refusal is not None
    assert (refused.refusal.why, await desk.blocks()) == (WhyRefused.NO_LONGER_FREE, {})


@pytest.mark.parametrize("ends", [Complete, Drop])
async def test_a_task_that_ends_early_frees_its_blocks_and_undo_brings_them_back(
    desk: PlanningDesk, ends: type[Complete | Drop]
) -> None:
    for title in ("Outline", "Quote"):
        await desk.task(title, 60)
    await desk.replan()
    blocks, events = await desk.blocks(), desk.events()

    await desk.run(ends(item_id=desk.ids["Outline"]))

    assert (await desk.blocks()).keys() == {"Quote"}
    change_set_id = await desk.delete_freed()
    assert await desk.matches()
    assert (await desk.desk.undo(change_set_id)).status_code == 200
    assert (await desk.blocks(), desk.events()) == (blocks, events)
    # Undone, there is nothing left to delete
    await desk.delete_freed()
    assert desk.events() == events


async def test_no_run_drops_a_task_or_breaks_a_firm_rule_without_your_word(desk: PlanningDesk) -> None:
    """The invariant of tech §3.6, over weeks from empty to far too full, with rules of every strength."""
    lunch = NoGoRule.model_validate({"starts": "12:00", "ends": "13:00"})
    await desk.run(AddRule(parameters=lunch, strength=Strength.ALWAYS))
    firm = NoGoRule.model_validate({"starts": "16:00", "ends": "18:00"})
    await desk.run(AddRule(parameters=firm, strength=Strength.ASK_FIRST))
    lengths, listed = itertools.cycle((45, 120, 240, 420)), set()
    for number in range(12):
        await desk.task(f"Task {number}", next(lengths), splittable=number % 3 == 0)
        if number % 4 != 3:
            continue
        planned = await desk.replan()
        assert planned.result is not None
        rows = await desk.desk.rows(PlannedBlock)
        listed = {each.item_id for each in planned.result.did_not_fit}
        assert {row.item_id for row in rows} | listed == set(desk.ids.values())
        assert {row.status for row in await desk.desk.rows(Item)} == {"not_started"}
        for row, day in itertools.product(rows, range(24, 28)):
            for starts_at, ends_at in ((at(day, 12), at(day, 13)), (at(day, 16), at(day, 18))):
                assert row.ends_at <= starts_at or row.starts_at >= ends_at
        assert all(at(24, 11) <= row.starts_at < row.ends_at <= at(27, 18) for row in rows)
    assert listed, "The last week is too full"
    # A length given is taken at the next replan, and one made too long is listed again, never dropped
    await desk.run(ChangeItem.model_validate({"item_id": desk.ids["Task 0"], "estimate_min": 5000}))
    planned = await desk.replan()
    assert planned.result is not None
    assert desk.ids["Task 0"] in {each.item_id for each in planned.result.did_not_fit}


async def test_what_you_changed_in_google_is_undone_there_too(desk: PlanningDesk) -> None:
    for title in ("Outline", "Quote"):
        await desk.task(title, 60)
    await desk.replan()
    blocks, before = await desk.blocks(), desk.events()
    moved, deleted = [(await desk.block(title)).google_event_id for title in ("Outline", "Quote")]
    assert moved is not None
    assert deleted is not None
    desk.move_in_google(moved, at(26, 13), at(26, 15))
    desk.desk.google.remove(desk.desk.jess, deleted)
    await desk.sync()
    assert (await desk.blocks()).keys() == {"Outline"}

    [followed] = [row for row in await desk.desk.rows(ChangeSet) if row.command == "blocks.follow_google"]

    assert followed.actor == "you"
    assert (await desk.desk.undo(followed.id)).status_code == 200
    assert (await desk.blocks(), desk.events()) == (blocks, before)
