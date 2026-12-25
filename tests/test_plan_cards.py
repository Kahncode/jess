"""The cards about the plan (features §7, D86): one for each matter, and what each answer does."""

from collections.abc import AsyncIterator
from datetime import date, timedelta
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands.scheduling.kinds import NoGoRule, Strength
from jess.commands.scheduling.rules import AddRule
from jess.commands.series import clock
from jess.db.database import Database
from jess.settings import JessSettings
from tests.calendar_copy import NOW
from tests.fake_calendar import ME
from tests.planning_desk import PlanningDesk, at, planning_desk


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[PlanningDesk]:
    monkeypatch.setattr(clock, "now", lambda: NOW)
    async with planning_desk(settings, database, user_id, tmp_path) as desk:
        # A block that starts now would be under way
        desk.busy("Call", at(24, 11), at(24, 12))
        yield desk


async def no_evenings(desk: PlanningDesk) -> UUID:
    """Nothing after 12:00: today is over then, and the rest of the week is off."""
    parameters = NoGoRule.model_validate({"starts": "12:00", "ends": "18:00"})
    desk.busy("Away", at(25, 0), at(28, 0), eventType="outOfOffice")
    return (await desk.run(AddRule(parameters=parameters, strength=Strength.ASK_FIRST))).id


async def test_a_due_task_that_does_not_fit_has_one_card_until_it_is_settled(desk: PlanningDesk) -> None:
    await no_evenings(desk)
    await desk.replan()
    await desk.task("Numbers", 60, due=date(2026, 12, 25))
    await desk.task("Not due", 5000)
    await desk.keep()

    [card] = await desk.cards()
    assert (card["kind"], card["item_id"]) == ("plan.no_fit", str(desk.ids["Numbers"]))
    assert [each["key"] for each in card["payload"]["options"]] == ["allow_exception", "next_week", "drop"]
    assert [day["away"] for day in card["beside"]["days"]] == [False, True]
    # A second check, and a replan, ask nothing new
    await desk.keep(daily=True)
    await desk.replan()
    assert [each["id"] for each in await desk.cards()] == [card["id"]]

    # Settled in the Week, it closes; undone, it is back
    moved = await desk.api.write(f"/api/plan/items/{desk.ids['Numbers']}/next-week")
    assert await desk.cards() == []
    assert (await desk.desk.undo(UUID(moved.json()["change_set_id"]))).status_code == 200
    [back] = await desk.cards()
    assert back["id"] == card["id"]

    # Settled in the Inbox, the Week has it no more, and it stays closed
    answered = await desk.answer(back, "next_week")
    assert answered.status_code == 200, answered.text
    assert [each["title"] for each in (await desk.api.api.get("/api/plan")).json()["did_not_fit"]] == ["Not due"]
    await desk.keep(daily=True)
    await desk.replan()
    assert await desk.cards() == []


async def test_dismissed_it_comes_back_only_when_something_material_changed(desk: PlanningDesk) -> None:
    await no_evenings(desk)
    await desk.task("Numbers", 60, due=date(2026, 12, 25))
    await desk.replan()
    [card] = await desk.cards()
    await desk.api.write(f"/api/decisions/{card['id']}/dismiss", {"version": card["version"]})
    desk.now += timedelta(minutes=30)
    await desk.keep(daily=True)
    await desk.replan()
    assert await desk.cards() == []

    await desk.change("Numbers", due="2026-12-24")
    await desk.keep(daily=True)
    assert [each["kind"] for each in await desk.cards()] == ["plan.no_fit"]


async def test_a_yes_plans_it_with_one_undo(desk: PlanningDesk) -> None:
    await no_evenings(desk)
    await desk.task("Numbers", 60, due=date(2026, 12, 25))
    await desk.replan()
    [card] = await desk.cards()

    answered = await desk.answer(card, "allow_exception")

    assert answered.status_code == 200, answered.text
    there = {"Numbers": (at(24, 12), at(24, 13), False)}
    assert (await desk.blocks(), await desk.cards()) == (there, [])
    assert await desk.matches()
    # The yes is kept: a replan leaves it there
    await desk.replan()
    assert await desk.blocks() == there
    assert (await desk.desk.undo(UUID(answered.json()["change_set_id"]))).status_code == 200
    assert (await desk.blocks(), desk.events()) == ({}, {})
    assert [each["id"] for each in await desk.cards()] == [card["id"]]


async def test_an_answer_that_came_too_late_says_so_and_offers_what_is_free_now(desk: PlanningDesk) -> None:
    await no_evenings(desk)
    await desk.task("Numbers", 60, due=date(2026, 12, 25))
    await desk.replan()
    [card] = await desk.cards()
    desk.busy("Dentist", at(24, 12), at(24, 14))

    late = await desk.answer(card, "allow_exception")

    assert late.status_code == 200, late.text
    assert (late.json()["change_set_id"], late.json()["value"]["card"]["state"]) == (None, "open")
    assert await desk.blocks() == {}
    [now] = await desk.cards()
    assert (now["id"], now["version"]) == (card["id"], card["version"] + 1)
    assert now["beside"]["exception_at"] == at(24, 14).astimezone(NOW.tzinfo).isoformat().replace("+00:00", "Z")
    # The first card can't be answered any more, the new one can; not while a calendar can't be read
    assert (await desk.answer(card, "allow_exception")).json()["error"] == "stale_decision"
    desk.desk.copy.jess.google.writes.events.refuses[ME] = (403, {})
    assert (await desk.answer(now, "allow_exception")).json()["error"] == "calendar_unread"
    desk.desk.copy.jess.google.writes.events.refuses.clear()
    assert (await desk.answer(now, "allow_exception")).status_code == 200
    assert (await desk.blocks())["Numbers"][:2] == (at(24, 14), at(24, 15))


async def test_an_urgent_task_that_needs_room_shows_what_would_move(desk: PlanningDesk) -> None:
    desk.busy("Away", at(25, 0), at(26, 0), eventType="outOfOffice")
    desk.busy("Course", at(24, 14), at(24, 18))
    await desk.task("Outline", 120)
    await desk.replan()
    before = await desk.blocks()
    assert before["Outline"][:2] == (at(24, 12), at(24, 14))
    await desk.task("Not urgent", 600)
    await desk.task("Contract", 60, due=date(2026, 12, 24))
    await desk.keep()

    assert await desk.blocks() == before
    [card] = await desk.cards()
    assert card["kind"] == "plan.moves"
    assert {each["title"] for each in card["beside"]["moves"]} == {"Outline", "Contract"}
    answered = await desk.answer(card, "move")
    assert answered.status_code == 200, answered.text
    after = await desk.blocks()
    assert after["Contract"][1] <= at(24, 14)
    assert after["Outline"][0] >= at(24, 12)
    assert await desk.matches()
    assert (await desk.desk.undo(UUID(answered.json()["change_set_id"]))).status_code == 200
    assert await desk.blocks() == before


async def late_numbers(desk: PlanningDesk) -> None:
    """Due on the 25th, planned on the 26th, with one time left before then that a rule is against."""
    parameters = NoGoRule.model_validate({"starts": "12:00", "ends": "18:00"})
    await desk.run(AddRule(parameters=parameters, strength=Strength.ASK_FIRST))
    desk.busy("Away", at(25, 0), at(26, 0), eventType="outOfOffice")
    await desk.task("Numbers", 60, due=date(2026, 12, 25))
    await desk.replan()
    assert (await desk.blocks())["Numbers"][0] == at(26, 9)


async def test_what_a_replan_puts_after_its_due_date_is_asked_about(desk: PlanningDesk) -> None:
    await late_numbers(desk)
    assert await desk.queued() == 1
    await desk.keep(daily=True)

    [card] = await desk.cards()
    assert [each["label"] for each in card["payload"]["options"]] == ["Allow today 12:00, this once", "Leave it there"]
    assert (await desk.answer(card, "move")).status_code == 200
    there = {"Numbers": (at(24, 12), at(24, 13), False)}
    assert await desk.blocks() == there
    await desk.replan()
    assert (await desk.blocks(), await desk.cards()) == (there, [])


@pytest.mark.parametrize("where", ["week", "google"])
async def test_moved_before_its_due_date_a_late_task_has_no_card(desk: PlanningDesk, where: str) -> None:
    await late_numbers(desk)
    await desk.keep(daily=True)
    assert len(await desk.cards()) == 1
    if where == "week":
        await desk.move("Numbers", at(24, 15), at(24, 16))
    else:
        event = (await desk.block("Numbers")).google_event_id
        assert event is not None
        desk.move_in_google(event, at(24, 15), at(24, 16))
        await desk.sync()
    assert (await desk.blocks())["Numbers"] == (at(24, 15), at(24, 16), True)
    assert await desk.cards() == []


async def conflicts_of_pinned(desk: PlanningDesk) -> None:
    """Two blocks you pinned, each with an appointment on it: one card about both."""
    for title, hour in (("Outline", 14), ("Quote", 16)):
        await desk.task(title, 60)
        await desk.replan()
        await desk.move(title, at(24, hour), at(24, hour + 1))
        desk.busy(f"On {title}", at(24, hour), at(24, hour + 1))
    await desk.keep()


async def test_a_pinned_block_on_something_keeps_its_card_through_a_replan(desk: PlanningDesk) -> None:
    await conflicts_of_pinned(desk)
    [card] = await desk.cards()
    assert {each["title"] for each in card["beside"]["moves"]} == {"Outline", "Quote"}
    await desk.queued()

    await desk.replan()

    # The other times it offers may be taken now, so the check looks again
    assert await desk.queued() == 1
    await desk.keep(daily=True)
    [still] = await desk.cards()
    assert still["id"] == card["id"]
    assert {each["title"] for each in still["beside"]["moves"]} == {"Outline", "Quote"}


async def test_settled_in_the_week_a_block_leaves_the_card_about_conflicts(desk: PlanningDesk) -> None:
    await conflicts_of_pinned(desk)
    [card] = await desk.cards()

    done = await desk.api.write(f"/api/items/{desk.ids['Outline']}/complete", {})
    assert done.status_code == 200, done.text
    [left] = await desk.cards()
    assert (left["id"], [each["title"] for each in left["beside"]["moves"]]) == (card["id"], ["Quote"])
    assert "Quote" in left["payload"]["title"]
    # The check has nothing to add: the card is as it would ask
    await desk.keep(daily=True)
    assert [(each["id"], each["version"]) for each in await desk.cards()] == [(left["id"], left["version"])]

    away = await desk.move("Quote", at(25, 9), at(25, 10))
    assert await desk.cards() == []
    assert (await desk.desk.undo(away)).status_code == 200
    assert [each["id"] for each in await desk.cards()] == [card["id"]]
    # Moved away and back by hand, it is on it again
    await desk.move("Quote", at(25, 9), at(25, 10))
    await desk.move("Quote", at(24, 16), at(24, 17))
    await desk.keep(daily=True)
    assert [[each["title"] for each in one["beside"]["moves"]] for one in await desk.cards()] == [["Quote"]]


async def test_a_card_closed_by_another_length_is_asked_again_while_it_does_not_fit(desk: PlanningDesk) -> None:
    desk.busy("Away", at(25, 0), at(26, 0), eventType="outOfOffice")
    desk.busy("Course", at(24, 14), at(24, 18))
    await desk.task("Outline", 120)
    await desk.replan()
    await desk.task("Contract", 60, due=date(2026, 12, 24))
    await desk.keep()
    [card] = await desk.cards()

    # The second is the length it had: the matter is open all along
    for minutes in (45, 60):
        await desk.change("Contract", estimate_min=minutes)
        assert await desk.cards() == []
        await desk.keep(daily=True)
        [card] = await desk.cards()
        assert card["payload"]["title"] == 'Make room for "Contract"?'

    # Dismissed, another length asks again too
    await desk.api.write(f"/api/decisions/{card['id']}/dismiss", {"version": card["version"]})
    await desk.keep(daily=True)
    assert await desk.cards() == []
    await desk.change("Contract", estimate_min=30)
    await desk.keep(daily=True)
    assert len(await desk.cards()) == 1
