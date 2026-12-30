"""A reminder and the end of its item (features §3): finished or dropped, its card goes and nothing more comes."""

import asyncio
from datetime import date, time, timedelta
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import event, select

from jess.commands import Actor, Command, execute, undo
from jess.commands.decisions.answering import AnswerDecision, DismissDecision
from jess.commands.decisions.templates import ChooseAnswer
from jess.commands.items.change import ChangeItem
from jess.commands.items.common import Status, get_item
from jess.commands.items.create import example_item
from jess.commands.items.lifecycle import BringBack, Complete, Drop
from jess.commands.reminders.commands import AddReminder
from jess.commands.reminders.delivery import DeliverReminder, claim_reminders
from jess.commands.reminders.views import At, BeforeDue
from jess.commands.series.commands import OnSchedule, SetRepeat
from jess.db.reminder_models import Reminder
from tests.items import run
from tests.reminder_desk import AT_1430, Jess, jess, now, remind

__all__ = ["jess", "now"]

LATER = AT_1430 + timedelta(hours=1)


async def do[T](jess: Jess, command: Command[T]) -> UUID:
    async with jess.database.transaction(user_id=jess.user_id) as session:
        change_set_id = (await execute(session, command, actor=Actor.YOU)).change_set_id
    assert change_set_id is not None
    return change_set_id


async def states(jess: Jess) -> list[str]:
    return [card.state for card in await jess.cards()]


async def snooze(jess: Jess) -> None:
    (card,) = await jess.cards()
    later = ChooseAnswer(option="in_an_hour")
    await do(jess, AnswerDecision(decision_id=card.id, version=card.version, answer=later))


@pytest.mark.parametrize("end", [Drop, Complete])
async def test_ending_a_task_takes_its_card_out_and_undo_puts_both_back(jess: Jess, end: type[Drop | Complete]) -> None:
    bank = await remind(jess, "Call the bank", At(at=AT_1430))
    await jess.runs_at(AT_1430)

    ended = await do(jess, end(item_id=bank))
    assert await states(jess) == ["dismissed"]
    async with jess.database.transaction(user_id=jess.user_id) as session:
        await undo(session, ended, actor=Actor.YOU)
    assert await states(jess) == ["open"]


@pytest.mark.parametrize(("dismissed_first", "state"), [(False, "open"), (True, "dismissed")])
async def test_opening_a_task_again_puts_back_only_a_card_that_was_still_waiting(
    jess: Jess, *, dismissed_first: bool, state: str
) -> None:
    bank = await remind(jess, "Call the bank", At(at=AT_1430))
    await jess.runs_at(AT_1430)
    (card,) = await jess.cards()
    if dismissed_first:
        await do(jess, DismissDecision(decision_id=card.id, version=card.version))

    await do(jess, Complete(item_id=bank))
    await do(jess, Drop(item_id=bank))
    await do(jess, BringBack(item_id=bank))  # still done: nothing to remind of
    assert await states(jess) == ["dismissed"]
    await do(jess, ChangeItem(item_id=bank, status=Status.NOT_STARTED))

    (back,) = await jess.cards()
    assert (back.state, back.material) == (state, card.material)


@pytest.mark.parametrize("end", [Drop, Complete])
@pytest.mark.parametrize("claimed", [False, True], ids=["to come", "on its way"])
async def test_a_reminder_to_come_never_arrives_for_an_ended_task(
    jess: Jess, end: type[Drop | Complete], *, claimed: bool
) -> None:
    bank = await remind(jess, "Call the bank", At(at=AT_1430))
    if claimed:
        async with jess.database.transaction(user_id=jess.user_id) as session:
            assert await claim_reminders(session, AT_1430, 10) == 1
    await do(jess, end(item_id=bank))

    await jess.runs_at(LATER)
    assert await jess.cards() == []


@pytest.mark.parametrize("snoozed", [False, True])
async def test_finishing_an_occurrence_from_its_page_ends_its_reminder_and_not_the_next_ones(
    jess: Jess, *, snoozed: bool
) -> None:
    async with jess.database.transaction(user_id=jess.user_id) as session:
        plants = (await example_item(session, "Water the plants")).id
        weekly = OnSchedule(rule="FREQ=WEEKLY;BYDAY=FR", starts_on=date(2090, 1, 6), times=[time(18)])
        await run(session, SetRepeat(item_id=plants, repeat=weekly))
        await run(session, AddReminder(item_id=plants, when=BeforeDue(days_before=1, at=time(9))))
    thursday = AT_1430.replace(day=5, hour=8, minute=0)  # 09:00 in Paris
    await jess.runs_at(thursday)
    if snoozed:
        await snooze(jess)

    await do(jess, Complete(item_id=plants))
    await jess.runs_at(thursday + timedelta(hours=2))
    ended = "answered" if snoozed else "dismissed"
    assert await states(jess) == [ended]
    await jess.runs_at(thursday + timedelta(days=7))
    assert await states(jess) == [ended, "open"]


async def test_a_reminder_arriving_while_its_task_is_changed_never_deadlocks(jess: Jess) -> None:
    bank = await remind(jess, "Call the bank", BeforeDue(days_before=1, at=time(14, 30)), due=date(2090, 1, 3))
    async with jess.database.transaction(user_id=jess.user_id) as session:
        reminder_id = (await session.execute(select(Reminder.id))).scalar_one()
        assert await claim_reminders(session, AT_1430, 10) == 1
    waits_for_the_item = asyncio.Event()

    def asks(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:  # noqa: ANN401 - SQLAlchemy's
        if "FROM items" in statement and "FOR UPDATE" in statement:
            waits_for_the_item.set()

    async def deliver() -> None:
        async with jess.database.transaction(user_id=jess.user_id) as session:
            command = DeliverReminder(reminder_id=reminder_id, due_at=AT_1430, claimed_at=AT_1430)
            await execute(session, command, actor=Actor.JESS)

    editing = jess.database.transaction(user_id=jess.user_id)
    async with asyncio.timeout(20), asyncio.TaskGroup() as both, editing as session:
        await get_item(session, bank, lock=True)
        event.listen(jess.database.engine.sync_engine, "before_cursor_execute", asks)
        both.create_task(deliver())
        await waits_for_the_item.wait()
        await execute(session, ChangeItem(item_id=bank, due=date(2090, 1, 4)), actor=Actor.YOU)

    assert await jess.cards() == []
    await jess.runs_at(AT_1430 + timedelta(days=1))
    assert await states(jess) == ["open"]
