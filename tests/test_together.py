"""A task done together with Jess (features §9a): its part before, one notification at its time, and the chat that opens."""

import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import delete, insert, text, update

from jess.commands.costs.limits import SetLimit
from jess.commands.item_work.keeping_up import CUT_AFTER_ACTING
from jess.commands.items.change import ChangeItem
from jess.commands.items.common import Owner
from jess.commands.items.lifecycle import Complete
from jess.commands.layer import Actor, ChangeSetRow, recording
from jess.commands.notifications.passing import pass_over
from jess.commands.pauses import PauseSpace, ResumeSpace
from jess.commands.planning.passed import find_slipped
from jess.commands.runs.starting import Restart, claim_due_wakes
from jess.commands.scheduling.windows import AddWindow
from jess.commands.series import clock
from jess.commands.settings import ChangeSettings
from jess.db.database import Database
from jess.db.planning_models import PlannedBlock
from jess.db.user import require_user
from jess.settings import JessSettings
from tests.chat_desk import ChatDesk
from tests.fake_openrouter import Reply, calls, says
from tests.task_desk import cards, do, ends, given, notes, runs_on
from tests.task_desk import pass_over as keep_up
from tests.test_chat_steering import said
from tests.test_routine_schedule import hours
from tests.work_desk import found, work, work_desk

# Far ahead, so that the worker's own clock finds nothing due: a Monday, in UTC
MONDAY = datetime.fromisoformat("2031-01-06T12:00:00+00:00")
AT = MONDAY + timedelta(days=1, hours=2)
HOUR = timedelta(hours=1)
SAYS = "I drafted three. The second is weak: shorten it, or replace it?"
OPENING = {"makes": "The exercises", "says": SAYS, "line": "I drafted three. One needs you."}
MADE = "1. The pitch\n2. Explain it"


class Together:
    """A desk with its clock, where you look at the app."""

    def __init__(self, desk: ChatDesk, monkeypatch: pytest.MonkeyPatch) -> None:
        self.desk, self.now = desk, MONDAY
        monkeypatch.setattr(clock, "now", lambda: self.now)

    async def planned(self, title: str = "Write the exercises", **fields: Any) -> tuple[UUID, UUID]:  # noqa: ANN401
        """A task you do together, and its block of an hour."""
        item_id, block_id = await given(self.desk, title, owner=Owner.TOGETHER, **fields), uuid.uuid7()
        await self.plan(
            lambda user: insert(PlannedBlock).values(
                id=block_id, user_id=user, item_id=item_id, kind="work", starts_at=AT, ends_at=AT + HOUR
            )
        )
        return item_id, block_id

    async def plan(self, write: Any) -> None:  # noqa: ANN401 - a statement, from the user's id
        """As a replan writes: a change of the blocks."""
        async with self.desk.work.transaction() as session:
            user = await require_user(session)
            async with recording(session, ChangeSetRow(actor=Actor.JESS, summary="Planned")):
                await session.execute(write(user))

    async def move(self, block_id: UUID, to: datetime) -> None:
        here = update(PlannedBlock).where(PlannedBlock.id == block_id)
        await self.plan(lambda _: here.values(starts_at=to, ends_at=to + HOUR))

    async def prepare(self, *answers: Reply) -> None:
        """The worker's pass, and what it started."""
        self.desk.outside.answers = list(answers)
        await keep_up(self.desk)
        await work(self.desk)

    async def at(self, moment: datetime) -> list[dict[str, Any]]:
        """It is that time: what is due is claimed, done and told. The notifications there are, by then."""
        self.now = moment
        async with self.desk.work.transaction() as session:
            await claim_due_wakes(session, moment, Restart(up_since=MONDAY, models_from=MONDAY, catch_ups_at_once=3))
        await work(self.desk)
        await self.desk.write("PUT", "/push/in-front", {"in_front": True}, status=204)
        async with self.desk.work.transaction() as session:
            await pass_over(session, moment)
        return await self.desk.read("/notifications")

    async def chat(self, told: dict[str, Any]) -> dict[str, Any]:
        return await self.desk.read(f"/chats/{told['opens'].removeprefix('/chats?open=')}")


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Together]:
    async with work_desk(settings, database, user_id, tmp_path, monkeypatch) as chats:
        together = Together(chats, monkeypatch)
        await do(chats, ChangeSettings(home_time_zone="UTC"))
        yield together


def prepared(**more: Any) -> Reply:  # noqa: ANN401
    return ends("done", MADE, **{"opening": OPENING, **more})


async def test_its_part_is_there_before_and_its_time_opens_one_chat_without_a_model(desk: Together) -> None:
    item_id, _ = await desk.planned()
    await desk.prepare()
    assert await runs_on(desk.desk, item_id) == []
    desk.now = AT - timedelta(hours=13)  # 01:00
    await desk.prepare(prepared())
    assert await notes(desk.desk, item_id) == [MADE]
    assert (await desk.desk.read(f"/items/{item_id}"))["status"] == "not_started"
    asked = len(desk.desk.outside.calls)

    assert await desk.at(AT - timedelta(minutes=1)) == []
    (told,) = await desk.at(AT)

    assert (told["kind"], told["state"]) == ("together", "sent")
    chat = await desk.chat(told)
    (first,) = chat["messages"]
    assert (first["author"], first["text"]) == ("jess", SAYS)
    assert chat["made"] == {"name": "The exercises", "text": MADE, "so_far": False}
    assert chat["together"]["item_id"] == str(item_id)
    (listed,) = (await desk.desk.read("/chats"))["chats"]
    assert datetime.fromisoformat(listed["together_until"]) == AT + HOUR
    # Once, whatever passes again
    assert len(await desk.at(AT + timedelta(minutes=5))) == 1
    assert len(desk.desk.outside.calls) == asked

    # What is said next is of a model, which knows what it prepared
    desk.desk.outside.answers = [says("Replaced.")]
    await desk.desk.talk("Replace it", chat["id"])
    assert SAYS in said(desk.desk.asked())
    assert MADE.splitlines()[1] in said(desk.desk.asked())


async def test_moved_it_notifies_at_its_new_time_only_and_taken_out_never(desk: Together) -> None:
    _, moved = await desk.planned("Moved")
    _, removed = await desk.planned("Removed")
    await desk.move(moved, AT + 2 * HOUR)
    await desk.plan(lambda _: delete(PlannedBlock).where(PlannedBlock.id == removed))
    assert await desk.at(AT) == []
    (told,) = await desk.at(AT + 2 * HOUR)
    assert told["title"] == 'Time for "Moved"'


async def test_in_quiet_hours_it_waits_and_goes_out_only_if_it_is_still_so(desk: Together) -> None:
    """Your window opens at 14:30, in the middle of both."""
    await do(desk.desk, AddWindow(name="Days", hours=hours(*((day, "14:30", "18:00") for day in range(5)))))
    await desk.planned("Kept")
    done, _ = await desk.planned("Done")
    assert {each["reason"] for each in await desk.at(AT)} == {"quiet_hours"}
    await do(desk.desk, Complete(item_id=done))
    states = {each["title"]: each["state"] for each in await desk.at(AT + HOUR / 2)}
    assert states == {'Time for "Kept"': "sent", 'Time for "Done"': "settled"}


async def test_when_it_could_not_prepare_the_notification_and_the_chat_say_so(desk: Together) -> None:
    await desk.planned()
    desk.now = AT - HOUR
    await desk.prepare(ends("failed", why="The notes are empty"))
    (told,) = await desk.at(AT)
    (first,) = (await desk.chat(told))["messages"]
    assert first["text"] == "I couldn't prepare my part. The notes are empty"
    lines = await found(desk.desk, "SELECT line FROM notifications")
    assert lines == [("I couldn't prepare my part.",)]
    # Tried again from its card, what it prepares then comes to the same chat
    (card,) = await cards(desk.desk)
    desk.desk.outside.answers = [prepared()]
    answer = {"version": card["version"], "answer": {"template": "choose", "option": "again"}}
    await desk.desk.write("POST", f"/decisions/{card['id']}/answer", answer)
    await work(desk.desk)
    assert [each["text"] for each in (await desk.chat(told))["messages"]][1:] == [SAYS]


async def test_held_by_a_limit_it_still_comes_and_says_why(desk: Together) -> None:
    item_id, _ = await desk.planned()
    await do(desk.desk, SetLimit(amount=Decimal(0)))
    desk.now = AT - HOUR
    await desk.prepare()
    (told,) = await desk.at(AT)
    assert await runs_on(desk.desk, item_id) == []
    assert "a spending limit is reached" in (await desk.chat(told))["messages"][0]["text"]


async def test_turned_off_it_does_not_notify_and_the_chat_is_there(desk: Together) -> None:
    await do(desk.desk, ChangeSettings(notify_together=False))
    await desk.planned()
    (told,) = await desk.at(AT)
    assert (told["state"], told["reason"]) == ("refused", "kind_off")
    (chat,) = (await desk.desk.read("/chats"))["chats"]
    assert (await desk.chat(told))["id"] == chat["id"]


async def test_it_is_prepared_again_only_when_the_task_changed(desk: Together) -> None:
    item_id, _ = await desk.planned()
    desk.now = AT - HOUR
    wrote = calls("items_change", item_id=str(item_id), title="Write the three exercises")
    await desk.prepare(wrote, prepared())
    await desk.prepare()
    assert await runs_on(desk.desk, item_id) == ["deliver"]
    await do(desk.desk, ChangeItem(item_id=item_id, title="Write two exercises"))
    await desk.prepare(prepared())
    assert await runs_on(desk.desk, item_id) == ["deliver", "deliver"]


async def test_let_go_before_its_end_it_is_prepared_once_the_task_is_together_again(desk: Together) -> None:
    item_id, _ = await desk.planned()
    await do(desk.desk, SetLimit(amount=Decimal(0)))
    desk.now = AT - HOUR
    await desk.prepare()
    await do(desk.desk, ChangeItem(item_id=item_id, owner=Owner.YOU))
    await do(desk.desk, ChangeItem(item_id=item_id, owner=Owner.TOGETHER))
    await do(desk.desk, SetLimit(amount=Decimal(20)))
    await desk.prepare(prepared())
    await desk.prepare()
    assert await runs_on(desk.desk, item_id) == ["deliver"]


async def test_stopped_by_a_pause_after_it_may_have_acted_the_chat_says_it_failed(desk: Together) -> None:
    item_id, _ = await desk.planned()
    desk.now = AT - HOUR
    await keep_up(desk.desk)
    async with desk.desk.work.transaction() as session:
        reached = (
            "INSERT INTO run_reached (id, user_id, run_id, at, host, method, result, status)"
            " SELECT uuidv7(), user_id, id, now(), 'shop.example', 'POST', 'reached', 200 FROM runs"
        )
        await session.execute(text(reached))
    where = UUID((await desk.desk.read(f"/items/{item_id}"))["space_id"])
    await do(desk.desk, PauseSpace(space_id=where))
    await do(desk.desk, ResumeSpace(space_id=where))
    (told,) = await desk.at(AT)
    assert await runs_on(desk.desk, item_id) == ["stopped"]
    assert (await desk.chat(told))["messages"][0]["text"] == f"I couldn't prepare my part. {CUT_AFTER_ACTING}"


async def test_not_done_it_slipped_and_its_new_time_opens_the_same_chat(desk: Together) -> None:
    item_id, block_id = await desk.planned()
    (first,) = await desk.at(AT)
    desk.now = AT + 2 * HOUR
    async with desk.desk.work.transaction() as session:
        assert [each.item_id for each in await find_slipped(session, desk.now)] == [item_id]
    await desk.move(block_id, AT + timedelta(days=1))
    again, _ = await desk.at(AT + timedelta(days=1))
    assert again["opens"] == first["opens"]


@pytest.mark.parametrize("told_later", [False, True])
async def test_what_its_part_read_is_a_source_of_the_chats_next_turn(desk: Together, *, told_later: bool) -> None:
    """What the chat sends out is checked against it (tech §1.5)."""
    other = await given(desk.desk, "Notes of another client", owner=Owner.YOU)
    item_id, _ = await desk.planned()
    reads = calls("items_read", item_id=str(other))
    if told_later:
        (told,) = await desk.at(AT)
        desk.desk.outside.answers = [says("Go on.")]
        chat_id = (await desk.desk.talk("Hello", (await desk.chat(told))["id"]))["id"]
        await do(desk.desk, ChangeItem(item_id=item_id, title="Write two exercises"))
        desk.now = AT - HOUR
        await desk.prepare(reads, prepared())
    else:
        desk.now = AT - HOUR
        await desk.prepare(reads, prepared())
        (told,) = await desk.at(AT)
        chat_id = (await desk.chat(told))["id"]
    desk.desk.outside.answers = [says("Sent.")]
    await desk.desk.talk("Send it", chat_id)
    turn = f"SELECT id FROM runs WHERE chat_id = '{chat_id}' ORDER BY id DESC LIMIT 1"  # noqa: S608
    query = f"SELECT run_id FROM run_sources WHERE item_id = '{other}' AND run_id = ({turn})"  # noqa: S608
    assert len(await found(desk.desk, query)) == 1


async def test_what_it_read_from_others_taints_the_chat(desk: Together) -> None:
    await desk.planned(tainted=True)
    desk.now = AT - HOUR
    await desk.prepare(prepared())
    await desk.at(AT)
    assert await found(desk.desk, "SELECT tainted FROM chats") == [(True,)]
