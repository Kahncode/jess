"""What you never get to, prepared by Jess (features §11, D196): what starts, what is offered, and what is left for you."""

from collections.abc import AsyncIterator
from datetime import date
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands.item_work.commands import StartWork
from jess.commands.items.common import Owner
from jess.commands.items.lifecycle import Complete
from jess.commands.layer import Actor, execute
from jess.commands.reviews.examples import example_run
from jess.commands.reviews.kinds import ReviewKind
from jess.commands.reviews.loose_ends import QuestionView, read_loose_ends
from jess.commands.reviews.opening import OpenReview
from jess.commands.reviews.rows import open_one
from jess.commands.slow_burn.commands import LeaveAlone, TurnSlowBurn
from jess.commands.slow_burn.finding import NeverGotTo, never_got_to
from jess.commands.slow_burn.preparing import MOST_A_WEEK, prepare
from jess.commands.work_offers.looking import look_for_work
from jess.db.database import Database
from jess.settings import JessSettings
from tests.chat_desk import ChatDesk
from tests.databases import ScratchDatabase
from tests.offers_desk import looked, new_space, nothing, offered, offers, say, without_a_model, works, yours
from tests.passing_days import days_pass
from tests.task_desk import cards, do, ends, given, notes
from tests.work_desk import found, work, work_desk

FORM = "fill in the form and list the documents"
PHOTO, SIGN = {"title": "Take the photo", "minutes": 20}, {"title": "Sign the form", "minutes": 5}


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[ChatDesk]:
    async with work_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


async def prepared(desk: ChatDesk) -> int:
    """The week's look, with the work that comes of it."""
    async with desk.work.transaction() as session:
        number = await prepare(session)
        await look_for_work(session)
    await work(desk)
    return number


async def never(desk: ChatDesk) -> list[NeverGotTo]:
    async with desk.work.transaction() as session:
        return await never_got_to(session)


async def loose_ends(desk: ChatDesk) -> list[QuestionView]:
    """Of a weekly review that opens now."""
    async with desk.work.transaction() as session:
        opened = OpenReview(kind=ReviewKind.WEEKLY, for_day=date(2027, 1, 4), run_id=await example_run(session))
        await execute(session, opened, actor=Actor.JESS)
        review = await open_one(session, ReviewKind.WEEKLY)
        assert review is not None
        return await read_loose_ends(session, review)


async def allow(desk: ChatDesk, home: UUID) -> None:
    """The kind of work, by the tick on the offer for another task, now done."""
    other = await without_a_model(desk, "Renew the ID card", home, "fill in its form")
    desk.outside.answers = [ends("done", "The form")]
    await say(desk, "do", dont_ask_again=True)
    await work(desk)
    await do(desk, Complete(item_id=other))


async def test_its_form_is_ready_and_its_steps_are_what_only_you_can_do(
    desk: ChatDesk, migrated_database: ScratchDatabase
) -> None:
    home = await new_space(desk, "Personal")
    await allow(desk, home)
    passport = await yours(desk, "Renew the passport", home, nothing(), estimate_min=120)
    days_pass(migrated_database, 35)
    (before,) = await never(desk)

    desk.outside.answers = [offers(FORM, kind="K1"), ends("done", "The form is filled in", left=[PHOTO, SIGN])]
    assert await prepared(desk) == 1
    assert (await works(desk))[-1] == ("Renew the passport", "you", True, FORM.capitalize())
    assert await notes(desk, passport) == ["The form is filled in"]

    # As if nothing happened to it, with the length and the next step of your part
    (after,) = await never(desk)
    assert (after.item, after.since, after.last) == (before.item, before.since, before.last)
    assert after.step is not None
    assert (after.step.title, after.left_min) == ("Take the photo", 25)
    assert (await desk.read(f"/items/{passport}"))["estimate_min"] == 25

    # Neither it nor its steps are looked at again
    asked = len(desk.outside.calls)
    assert await prepared(desk) == 0
    await looked(desk)
    assert len(desk.outside.calls) == asked

    assert await cards(desk) == []
    (question,) = await loose_ends(desk)
    assert question.prepared is not None
    assert question.prepared.ready == [FORM]
    assert [each.title for each in question.prepared.left] == ["Take the photo", "Sign the form"]
    assert [each["kind"] for each in await cards(desk)] == ["reviews.weekly"]

    # Not right: the steps of the new work take the place of the others, which it is told of
    left = await found(desk, "SELECT id FROM items WHERE origin_kind = 'jess_left' ORDER BY id")
    asked = len(desk.outside.calls)
    desk.outside.answers = [ends("done", "Another form", left=[SIGN])]
    await do(desk, StartWork(item_id=passport, said="It is the wrong form", not_right=True))
    await work(desk)
    told = desk.outside.calls[asked].content.decode()
    assert all(f"- {step}" in told for (step,) in left)
    steps = await found(desk, "SELECT title FROM items WHERE origin_kind = 'jess_left' AND status <> 'dropped'")
    assert steps == [("Sign the form",)]


async def test_not_allowed_it_is_offered_once_until_you_leave_it_alone(
    desk: ChatDesk, migrated_database: ScratchDatabase
) -> None:
    home = await new_space(desk, "Personal")
    passport = await yours(desk, "Renew the passport", home, nothing())
    days_pass(migrated_database, 35)
    desk.outside.answers = [offers(FORM)]
    assert [await prepared(desk), await prepared(desk)] == [1, 0]
    assert len(await offered(desk)) == 1
    assert await works(desk) == []

    await do(desk, LeaveAlone(item_id=passport))
    assert await offered(desk) == []


@pytest.mark.parametrize("how", ["left alone", "off"])
async def test_what_you_leave_alone_or_turn_off_is_never_looked_at(
    desk: ChatDesk, migrated_database: ScratchDatabase, how: str
) -> None:
    home = await new_space(desk, "Personal")
    passport = await yours(desk, "Renew the passport", home, nothing())
    days_pass(migrated_database, 35)
    asked = len(desk.outside.calls)
    await do(desk, LeaveAlone(item_id=passport) if how == "left alone" else TurnSlowBurn(space_id=home, on=False))
    assert await prepared(desk) == 0
    assert len(desk.outside.calls) == asked


async def test_a_few_are_looked_at_a_week_the_best_first(desk: ChatDesk, migrated_database: ScratchDatabase) -> None:
    home = await new_space(desk, "Personal")
    for number in range(MOST_A_WEEK + 1):
        # The oldest waited the longest
        await given(desk, f"Task {number}", owner=Owner.YOU, space_id=home)
        days_pass(migrated_database, 28)
    async with desk.work.transaction() as session:
        assert await prepare(session) == MOST_A_WEEK
    query = "SELECT i.title FROM work_looks l JOIN items i ON i.id = l.item_id WHERE never_at IS NOT NULL ORDER BY 1"
    assert await found(desk, query) == [(f"Task {number}",) for number in range(MOST_A_WEEK)]
    async with desk.work.transaction() as session:
        assert [await prepare(session), await prepare(session)] == [1, 0]


async def test_on_a_task_you_get_to_what_is_left_is_only_noted(desk: ChatDesk) -> None:
    home = await new_space(desk, "Personal")
    passport = await yours(desk, "Renew the passport", home, offers(FORM))
    desk.outside.answers = [ends("done", "The form is filled in", left=[SIGN])]
    await say(desk, "do")
    await work(desk)
    assert "Left for you:\n- Sign the form" in await notes(desk, passport)
    assert await found(desk, "SELECT id FROM items WHERE origin_kind = 'jess_left'") == []
