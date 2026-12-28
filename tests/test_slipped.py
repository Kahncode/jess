"""A task that slipped (features §12; tech §3.13, D153, D159): its new time, what is asked instead, and the third time."""

import json
from collections.abc import AsyncIterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.items.change import ChangeItem
from jess.commands.items.common import Status
from jess.commands.items.lifecycle import BringBack, Complete, Drop
from jess.commands.planning import keeping
from jess.commands.series import clock
from jess.db.database import Database
from jess.db.models import ChangeSet, PlannedBlock
from jess.settings import JessSettings
from tests.fake_calendar import ME
from tests.planning_desk import PlanningDesk, at, planning_desk

TODAY = date(2026, 12, 24)


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[PlanningDesk]:
    async with planning_desk(settings, database, user_id, tmp_path) as desk:
        monkeypatch.setattr(clock, "now", lambda: desk.now)
        # A block that starts now would be under way
        desk.busy("Call", at(24, 11), at(24, 12))
        yield desk


async def rows(desk: PlanningDesk) -> dict[UUID, tuple[Any, ...]]:
    return {
        row.id: (row.item_id, row.starts_at, row.ends_at, row.pinned, row.google_event_id)
        for row in await desk.desk.rows(PlannedBlock)
    }


async def to_come(desk: PlanningDesk, title: str) -> list[PlannedBlock]:
    every = await desk.desk.rows(PlannedBlock)
    return [row for row in every if row.item_id == desk.ids[title] and row.ends_at and row.ends_at > desk.now]


async def day(desk: PlanningDesk, on: date = TODAY) -> dict[str, Any]:
    return (await desk.api.api.get(f"/api/plan/slipped/{on.isoformat()}")).json()


async def test_a_days_slips_find_free_time_together_and_undo_puts_them_all_back(desk: PlanningDesk) -> None:
    for title in ("Bank", "Parcel", "Ticked"):
        await desk.task(title, 60)
    await desk.replan()
    await desk.task("Pinned", 60)
    await desk.replan()
    await desk.move("Pinned", at(25, 9), at(25, 10))
    desk.now = at(24, 18)
    before = await rows(desk)
    assert [each["now"] for each in (await day(desk))["tasks"]] == [None] * 3
    # Before the day's plan is over, nothing looks at it
    assert await desk.keep()
    assert await rows(desk) == before
    await desk.run(Complete(item_id=desk.ids["Ticked"]))

    assert await desk.keep(slipped=True)

    after = await rows(desk)
    assert {key: after[key] for key in before} == before
    new = [after[key] for key in after.keys() - before.keys()]
    assert {each[0] for each in new} == {desk.ids["Bank"], desk.ids["Parcel"]}
    # The first free times, past the pinned one
    assert sorted(each[1] for each in new) == [at(25, 10), at(25, 11)]
    assert await desk.matches()
    told = {each["title"]: each for each in (await day(desk))["tasks"]}
    assert told.keys() == {"Bank", "Parcel"}
    assert {each["put_off"] for each in told.values()} == {1}
    [change_set_id] = {each["change_set_id"] for each in told.values()}

    assert (await desk.desk.undo(UUID(change_set_id))).status_code == 200
    assert await rows(desk) == before
    assert await desk.matches()
    # And it isn't done again
    assert await desk.keep(slipped=True)
    assert await rows(desk) == before
    assert {each["change_set_id"] for each in (await day(desk))["tasks"]} == {None}


async def test_done_after_all_gives_its_new_time_back(desk: PlanningDesk) -> None:
    await desk.task("Bank", 60)
    await desk.replan()
    before = await rows(desk)
    desk.now = at(24, 18)
    await desk.keep(slipped=True)
    assert len(await to_come(desk, "Bank")) == 1

    await desk.run(Complete(item_id=desk.ids["Bank"]))
    await desk.delete_freed()

    assert await rows(desk) == before
    assert await desk.matches()
    [told] = (await day(desk))["tasks"]
    assert (told["done"], told["now"]) == (True, None)


async def test_ticked_while_its_new_time_is_looked_for_it_gets_none(
    desk: PlanningDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    await desk.task("Bank", 60)
    await desk.replan()
    before = await rows(desk)
    desk.now = at(24, 18)
    around = keeping.get_around

    async def ticked_meanwhile(*given: Any) -> Any:  # noqa: ANN401
        monkeypatch.setattr(keeping, "get_around", around)
        await desk.run(Complete(item_id=desk.ids["Bank"]))
        return await around(*given)

    monkeypatch.setattr(keeping, "get_around", ticked_meanwhile)
    assert await desk.keep(slipped=True)
    assert await rows(desk) == before


async def full(desk: PlanningDesk) -> None:
    """Nothing is free until the week ends."""
    desk.busy("Away", at(25, 9), at(27, 18))


async def test_what_needs_a_yes_is_one_card_with_the_ways_out_there_are(desk: PlanningDesk) -> None:
    await desk.task("Slides", 120, due=date(2026, 12, 24))
    await desk.task("Bank", 60)
    await desk.replan()
    desk.now = at(24, 18)
    before = await rows(desk)

    assert await desk.keep(slipped=True)

    # Late is for you to say; the other one just moves
    assert len(await to_come(desk, "Bank")) == 1
    [card] = await desk.cards()
    assert (card["kind"], card["item_id"]) == ("plan.moves", str(desk.ids["Slides"]))
    assert [each["key"] for each in card["payload"]["options"]] == ["move", "next_week", "drop"]
    # Once, whatever looks again
    await desk.keep(slipped=True)
    await desk.keep(daily=True)
    assert [(each["id"], each["version"]) for each in await desk.cards()] == [(card["id"], card["version"])]
    answered = await desk.answer(card, "move")
    assert answered.status_code == 200, answered.text
    assert len(await to_come(desk, "Slides")) == 1
    assert before.items() <= (await rows(desk)).items()
    assert await desk.cards() == []


async def test_with_no_room_left_it_is_asked_about_and_moves_nothing(desk: PlanningDesk) -> None:
    await desk.task("Bank", 60)
    await desk.replan()
    await full(desk)
    desk.now = at(24, 18)
    before = await rows(desk)

    assert await desk.keep(slipped=True)

    assert await rows(desk) == before
    [card] = await desk.cards()
    assert [each["key"] for each in card["payload"]["options"]] == ["next_week", "drop"]
    assert (await day(desk))["tasks"][0]["decision_id"] == card["id"]
    # The daily check keeps it
    await desk.keep(daily=True)
    assert [each["id"] for each in await desk.cards()] == [card["id"]]


async def test_a_calendar_that_cant_be_read_moves_nothing_and_says_why(desk: PlanningDesk) -> None:
    await desk.task("Bank", 60)
    await desk.replan()
    desk.now = at(24, 18)
    before = await rows(desk)
    google = desk.desk.copy.jess.google
    google.writes.events.refuses[ME] = (403, {})
    await desk.poll()

    assert not await desk.keep(slipped=True)

    assert await rows(desk) == before
    told = await day(desk)
    assert told["refusal"]["why"] == "calendar_unread"
    assert told["refusal"]["unread"]
    [failed] = [row for row in await desk.desk.rows(ChangeSet) if row.failure is not None]
    assert "calendar" in failed.failure
    google.writes.events.refuses.clear()
    assert await desk.keep(slipped=True)
    assert len(await to_come(desk, "Bank")) == 1


async def slip(desk: PlanningDesk, title: str) -> None:
    """Its next time passes, and the day is over."""
    [block] = await to_come(desk, title)
    assert block.ends_at is not None
    desk.now = block.ends_at + timedelta(minutes=1)
    assert await desk.keep(slipped=True)


async def test_the_third_time_asks_once_and_gives_no_date_until_it_is_answered(desk: PlanningDesk) -> None:
    await desk.task("Boiler", 60)
    await desk.replan()
    await slip(desk, "Boiler")
    await slip(desk, "Boiler")
    assert await desk.cards() == []

    await slip(desk, "Boiler")

    [card] = await desk.cards()
    assert card["kind"] == "plan.in_the_way"
    assert [each["event_there"] for each in card["beside"]["times"]] == [False] * 3
    # Neither the evening, a check, a replan nor Later gives it a date, or asks again
    later = await desk.api.write(f"/api/decisions/{card['id']}/dismiss", {"version": card["version"]})
    assert later.status_code == 200
    await desk.keep(slipped=True)
    await desk.keep(daily=True)
    await desk.replan()
    assert await to_come(desk, "Boiler") == []
    [still] = await desk.cards()
    assert still["id"] == card["id"]

    answered = await desk.answer(still, "first_step")

    assert answered.status_code == 200, answered.text
    chat = (await desk.api.api.get(f"/api/chats/{answered.json()['value']['chat_id']}")).json()
    assert "The first step is unclear" in json.dumps(chat)
    assert str(desk.ids["Boiler"]) in json.dumps(chat)
    await desk.replan()
    assert len(await to_come(desk, "Boiler")) == 1
    assert await desk.cards() == []


@pytest.mark.parametrize("ended", ["dropped", "finished"])
async def test_ended_then_open_again_it_is_asked_again_before_any_date(desk: PlanningDesk, ended: str) -> None:
    await desk.task("Boiler", 60)
    await desk.replan()
    for _ in range(3):
        await slip(desk, "Boiler")
    boiler, finished = desk.ids["Boiler"], ended == "finished"
    await desk.run(Complete(item_id=boiler) if finished else Drop(item_id=boiler))
    assert await desk.cards() == []
    await desk.run(ChangeItem(item_id=boiler, status=Status.NOT_STARTED) if finished else BringBack(item_id=boiler))

    await desk.replan()

    [again] = await desk.cards()
    assert (again["kind"], again["item_id"]) == ("plan.in_the_way", str(boiler))
    assert await to_come(desk, "Boiler") == []


async def test_moved_by_you_counts_and_progress_starts_again(desk: PlanningDesk) -> None:
    await desk.task("Boiler", 60)
    await desk.replan()
    await slip(desk, "Boiler")
    [block] = await to_come(desk, "Boiler")
    assert block.ends_at is not None
    desk.now = block.ends_at + timedelta(minutes=1)
    to = {
        "starts_at": (desk.now + timedelta(hours=1)).isoformat(),
        "ends_at": (desk.now + timedelta(hours=2)).isoformat(),
    }
    assert (await desk.api.write(f"/api/blocks/{block.id}/move", to)).status_code == 200
    assert {each["put_off"] for each in (await day(desk))["tasks"]} | {
        each["put_off"] for each in (await day(desk, TODAY + timedelta(days=1)))["tasks"]
    } == {2}

    await slip(desk, "Boiler")
    [card] = await desk.cards()
    assert card["kind"] == "plan.in_the_way"

    await desk.run(ChangeItem(item_id=desk.ids["Boiler"], status=Status.IN_PROGRESS))
    await desk.replan()
    assert await desk.cards() == []
    assert len(await to_come(desk, "Boiler")) == 1


async def test_a_time_an_appointment_took_isnt_put_off(desk: PlanningDesk) -> None:
    await desk.task("Bank", 60)
    await desk.replan()
    [block] = await to_come(desk, "Bank")
    assert block.starts_at is not None
    assert block.ends_at is not None
    # Too late for Jess to move it out of the way
    desk.busy("Lunch ran over", block.starts_at, block.ends_at)
    desk.now = at(24, 18)

    assert await desk.keep(slipped=True)

    [told] = (await day(desk))["tasks"]
    assert (told["put_off"], told["taken_by"]) == (0, ["Lunch ran over"])
    assert told["now"] is not None
