"""Following up when nobody answers (features §13): what is followed, when it is asked again, and what stops it."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands.mail_follow_ups import chasing, keeping
from jess.db.database import Database
from jess.providers.problems import UnreachableError
from jess.settings import JessSettings
from tests.conftest import write_headers
from tests.mail_follow_desk import AWAY, FOLLOW_UP, Following, asks
from tests.mail_replies_desk import ADA, WANTS_AN_ANSWER, Replies, replies_desk, writes
from tests.mail_sorting_desk import read, to_do


@pytest.fixture
async def replies(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Replies]:
    async with replies_desk(settings, database, user_id, tmp_path, monkeypatch) as made:
        yield made


@pytest.fixture
def desk(replies: Replies, monkeypatch: pytest.MonkeyPatch) -> Following:
    return Following(replies.mail, monkeypatch)


async def test_an_email_nobody_answered_is_asked_again_in_its_thread_with_your_yes(
    desk: Following, replies: Replies
) -> None:
    thread = await desk.ask()
    (line,) = await desk.lines()
    assert line["kind"] == "follow_up"
    assert ADA in line["waits"]["said"]
    await desk.wake(days=6)
    assert await desk.cards() == []

    # A rule that lets Jess write to Ada doesn't send what nobody asked for
    await replies.effects.allow(ADA, action="mail.send", connection=replies.connection)
    await desk.wake(FOLLOW_UP, days=8)
    (card,) = await desk.cards()
    assert (card["payload"]["no_label"], card["payload"]["tick"]) == ("Wait a week", None)
    assert await desk.lines() == []
    assert await replies.yes(card) == "done"
    assert replies.sent[-1]["threadId"] == thread

    # What Jess sent asks again too, without a model
    await desk.poll()
    await desk.wake()
    assert len(await desk.lines()) == 1


async def test_one_that_asks_for_nothing_is_not_followed(desk: Following) -> None:
    desk.send("Thank you, that's all.")
    await desk.wake(asks(waits=False))
    await desk.wake(days=30)
    assert (await desk.lines(), await desk.cards()) == ([], [])


async def test_an_answer_in_time_leaves_no_card(desk: Following) -> None:
    desk.answer(await desk.ask())
    await desk.wake(days=8)
    assert (await desk.lines(), await desk.cards()) == ([], [])


async def test_nor_does_one_in_the_minute_before_it(desk: Following) -> None:
    thread = await desk.ask()
    await desk.poll(datetime.now(UTC) + timedelta(days=8))
    # In the mailbox, and not found yet
    desk.answer(thread)
    await desk.wake(days=8, poll=False)
    assert await desk.cards() == []
    assert desk.mail.box.drafts == {}


async def test_an_answer_closes_the_card_and_takes_the_draft_away(desk: Following, replies: Replies) -> None:
    thread = await desk.ask()
    await desk.wake(FOLLOW_UP, days=8)
    assert len(await desk.cards()) == 1
    desk.answer(thread)
    await desk.poll()
    assert await desk.cards() == []
    await replies.later()
    assert desk.mail.box.drafts == {}


async def test_a_mailbox_that_fails_after_the_draft_is_written_only_delays_the_card(
    desk: Following, replies: Replies, monkeypatch: pytest.MonkeyPatch
) -> None:
    await desk.ask()
    with monkeypatch.context() as cut:

        async def unreachable(*_: object) -> None:
            raise UnreachableError

        cut.setattr(chasing, "offer", unreachable)
        await desk.wake(FOLLOW_UP, days=8)
    assert await desk.cards() == []
    await desk.poll()
    await replies.later()
    assert desk.mail.box.drafts == {}
    await desk.wake(FOLLOW_UP, days=9)
    assert (len(await desk.cards()), len(desk.mail.box.drafts)) == (1, 1)


async def test_an_out_of_office_answer_moves_the_wait_to_their_return(desk: Following) -> None:
    thread = await desk.ask()
    back = datetime.now(UTC).date() + timedelta(days=20)
    desk.answer(thread, "I am away.", headers=AWAY)
    await desk.poll()
    await desk.mail.wake(read({"back_on": back.isoformat()}))
    (line,) = await desk.lines()
    assert line["next_at"][:10] == (back + timedelta(days=1)).isoformat()
    await desk.wake(days=19)
    assert await desk.cards() == []
    await desk.wake(FOLLOW_UP, days=22)
    assert len(await desk.cards()) == 1


async def test_it_is_asked_once_each_time_you_say_to_wait(
    desk: Following, replies: Replies, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(keeping, "UNDO_FOR", timedelta())
    await desk.ask()
    # Down for a month: it comes once
    await desk.wake(FOLLOW_UP, days=30)
    await desk.wake(days=31)
    (card,) = await desk.cards()
    await desk.mail.answer(card, approved=False)
    await replies.later()
    await desk.wake(days=6)
    assert (await desk.cards(), desk.mail.box.drafts) == ([], {})
    await desk.wake(FOLLOW_UP, days=8)
    assert len(await desk.cards()) == 1
    await desk.wake(days=9)
    assert len(await desk.cards()) == 1


async def test_the_label_follows_whatever_the_email_says_and_taking_it_off_stops_it(desk: Following) -> None:
    thread = desk.send("Thank you.")
    await desk.wake(asks(waits=False))
    await desk.label(thread, "Jess: follow")
    assert len(await desk.lines()) == 1
    await desk.label(thread, "Jess: follow", on=False)
    await desk.wake(days=8)
    assert (await desk.lines(), await desk.cards()) == ([], [])


async def test_taking_the_label_off_closes_the_card_of_an_old_email(desk: Following) -> None:
    # Too old to be asked what it waits for
    thread = desk.send(at=datetime.now(UTC) - timedelta(days=5))
    await desk.poll()
    await desk.label(thread, "Jess: follow")
    await desk.wake(FOLLOW_UP, days=8)
    assert len(await desk.cards()) == 1
    await desk.label(thread, "Jess: follow", on=False)
    assert await desk.cards() == []


async def test_a_managed_thread_writes_every_reply_and_sends_only_to_those_you_allowed(
    desk: Following, replies: Replies
) -> None:
    await replies.receive()
    (email,) = desk.mail.box.messages.values()
    await desk.label(email["threadId"], "Jess: manage")
    # In the whole space isn't by name
    await replies.effects.allow(None, action="mail.send", connection=replies.connection)
    await desk.mail.wake(read(WANTS_AN_ANSWER), writes("Monday works."))
    assert len(await desk.cards()) == 1
    assert replies.sends == []


async def test_a_paused_space_holds_it(desk: Following) -> None:
    await desk.ask()
    path = f"/api/spaces/{desk.mail.jess.space}"
    assert (await desk.mail.jess.api.post(f"{path}/pause", json={}, headers=write_headers())).is_success
    await desk.wake(days=8)
    assert (await desk.cards(), (await desk.lines())[0]["group"]) == ([], "paused")
    assert (await desk.mail.jess.api.post(f"{path}/resume", headers=write_headers())).is_success
    await desk.wake(FOLLOW_UP, days=8)
    assert len(await desk.cards()) == 1


async def _wait(desk: Following, item: str, *, who: str = "Ada", what: str = "The plan", days: int = 3) -> None:
    body = {"who": who, "what": what, "chase_on": (datetime.now(UTC).date() + timedelta(days=days)).isoformat()}
    path = f"/api/items/{item}/wait"
    assert (await desk.mail.jess.api.post(path, json=body, headers=write_headers())).is_success


async def _waits(desk: Following) -> str:
    item = await desk.item("Order the floor")
    await _wait(desk, item)
    return item


async def test_a_task_that_waits_is_chased_at_its_date_and_waits_no_more_once_answered(desk: Following) -> None:
    item = await _waits(desk)
    await desk.wake(days=1)
    assert await desk.cards() == []
    await desk.wake(writes("Could you send me the plan?", subject="The plan"), days=4)
    (card,) = await desk.cards()
    assert ADA in card["payload"]["title"]
    await desk.mail.receive("The plan", at=datetime.now(UTC))
    assert (await desk.cards(), await desk.status(item)) == ([], "not_started")
    (came,) = await desk.cards("mail.answer_came")
    assert came["item_id"] == item
    # Your undo stays
    await desk.undo("mail.end_wait")
    await desk.poll()
    assert await desk.status(item) == "waiting"


@pytest.mark.parametrize("stop", ["pause", "drop"])
async def test_a_dropped_task_or_one_jess_is_paused_on_is_not_chased(desk: Following, stop: str) -> None:
    item = await _waits(desk)
    if stop == "drop":
        assert (await desk.mail.jess.write(f"/api/items/{item}/drop")).is_success
    else:
        path, body = f"/api/items/{item}", {"jess_paused": True}
        assert (await desk.mail.jess.api.patch(path, json=body, headers=write_headers())).is_success
    await desk.wake(days=4)
    assert await desk.cards() == []


async def _tasks(desk: Following, replies: Replies, *titles: str) -> list[str]:
    """Tasks found in one email of Ada's, which you accepted."""
    await replies.effects.allow(None, action="add.mail.task")
    await desk.mail.receive("The floor", at=datetime.now(UTC) - timedelta(hours=1))
    await desk.mail.wake(read(to_do(*titles)))
    query = "SELECT id FROM items WHERE title = :title"
    return [str((await desk.mail.run(query, title=each)).scalar_one()) for each in titles]


async def test_nobody_else_in_the_thread_is_asked_for_someone_jess_does_not_know(
    desk: Following, replies: Replies
) -> None:
    (item,) = await _tasks(desk, replies, "Fix the tap")
    await _wait(desk, item, who="Bob the plumber")
    await desk.wake(days=4)
    assert (await desk.lines(), await desk.cards()) == ([], [])
    await desk.mail.receive("The tap", at=datetime.now(UTC))
    assert await desk.status(item) == "waiting"


async def test_two_tasks_that_wait_on_one_thread_are_asked_for_at_once_and_end_with_one_answer(
    desk: Following, replies: Replies
) -> None:
    floor, tap = await _tasks(desk, replies, "Order the floor", "Fix the tap")
    await _wait(desk, tap, who=ADA, what="The tap's size", days=4)
    await _wait(desk, floor, who=ADA, what="The plan", days=3)
    await desk.wake(days=2)
    assert await desk.cards() == []
    # On the first day of the two
    (line,) = await desk.lines()
    assert line["item_id"] == floor
    await desk.wake(FOLLOW_UP, days=3.9)
    assert len(await desk.cards()) == 1
    desk.answer(next(iter(desk.mail.box.messages.values()))["threadId"], at=datetime.now(UTC) + timedelta(seconds=1))
    await desk.poll()
    assert [await desk.status(each) for each in (floor, tap)] == ["not_started", "not_started"]
    assert (await desk.cards(), await desk.lines()) == ([], [])


async def _task(desk: Following, replies: Replies, *, answers: bool = True) -> tuple[str, str]:
    """A task found in an email of Ada's, which you accepted. And the thread."""
    await replies.effects.allow(None, action="add.mail.task")
    await desk.mail.receive("The floor", at=datetime.now(UTC) - timedelta(hours=1))
    to_do = {"title": "Tell Ada which floor", "answers": answers}
    await desk.mail.wake(read({"needs_user": True, "calls_for": ["task"], "to_do": [to_do]}))
    item = (await desk.mail.run("SELECT id FROM items WHERE title = 'Tell Ada which floor'")).scalar_one()
    return str(item), next(iter(desk.mail.box.messages.values()))["threadId"]


async def test_your_own_answer_closes_the_task_with_undo(desk: Following, replies: Replies) -> None:
    item, thread = await _task(desk, replies)
    # Someone else's, or yours from before the task was made, isn't one
    desk.answer(thread)
    desk.send("Which one?", thread=thread, at=datetime.now(UTC) - timedelta(minutes=30))
    await desk.poll()
    assert await desk.status(item) == "not_started"
    desk.send("The oak one.", thread=thread, at=datetime.now(UTC) + timedelta(seconds=1))
    await desk.poll()
    assert await desk.status(item) == "done"
    await desk.undo("mail.close_answered")
    await desk.poll()
    assert await desk.status(item) == "not_started"


async def test_a_task_that_takes_more_than_an_answer_stays(desk: Following, replies: Replies) -> None:
    item, thread = await _task(desk, replies, answers=False)
    desk.send("I will.", thread=thread, at=datetime.now(UTC) + timedelta(seconds=1))
    await desk.poll()
    assert await desk.status(item) == "not_started"
