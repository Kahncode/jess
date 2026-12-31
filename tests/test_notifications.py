"""What may interrupt you (tech §3.12), from a card to the phone: when, once, and why. The gate alone: test_notification_gate.py."""

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import pytest
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError

from jess.commands.decisions import answering
from jess.commands.notifications import passing
from jess.commands.notifications.candidates import note_check_in
from jess.commands.reminders.commands import KIND as REMINDER
from jess.commands.runs.cards import FAILED, matter_key
from jess.commands.settings import ChangeSettings
from jess.db.database import Database
from jess.settings import JessSettings
from tests.conftest import write_headers
from tests.fake_push import Device
from tests.notification_desk import MONDAY, QUESTION, NotificationDesk
from tests.push_desk import push_desk
from tests.test_events import next_message, stream

NIGHT = timedelta(hours=8)  # 20:00
TO_MORNING = timedelta(hours=13)  # then 09:00
QUIET = "These are your quiet hours. I tell you when they end, at Tue 07/01 09:00."


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[NotificationDesk]:
    async with push_desk(settings, database, user_id, tmp_path) as push, push.browser() as phone:
        desk = NotificationDesk(push, phone, await push.subscribe(phone), monkeypatch)
        await desk.settle()
        yield desk


async def fail(desk: NotificationDesk, attempt: int, incident: str = "first") -> None:
    material = incident if attempt == 0 else f"{incident}:day{attempt}"
    more: dict[str, Any] = {"kind": FAILED, "matter_key": matter_key(FAILED, "backups.off_site", "s"), "again": True}
    await desk.ask("Backups failed", material=material, **more)


async def test_a_card_that_cannot_wait_reaches_the_phone_and_activity_says_why(desk: NotificationDesk) -> None:
    card = await desk.ask("Dentist: Thursday or Tuesday?")
    await desk.ask("Rename a label?", by=None)
    assert await desk.later() == ["Dentist: Thursday or Tuesday?"]
    assert card is not None
    (message,) = desk.device.messages
    assert (message["body"], message["opens"]) == ("They close soon.", f"/inbox?open={card.id}")

    (entry, *_) = (await desk.read("activity"))["entries"]
    assert entry["summary"] == "Notified you: Dentist: Thursday or Tuesday?"
    (told,) = entry["notified"]
    assert told["why"] == "It had to be decided by 13:00, and you have no check-in before that."
    assert len(told["devices"]) == 1
    # Once, though the card stays open and is raised again as it is
    await desk.ask("Dentist: Thursday or Tuesday?")
    assert await desk.later(timedelta(hours=1)) == []
    assert "Rename a label?" not in await desk.listed()


async def test_at_night_only_a_reminder_and_a_check_in_come_and_the_rest_in_the_morning(desk: NotificationDesk) -> None:
    desk.now += NIGHT
    settled = [await desk.ask("Answered"), await desk.ask("Dismissed")]
    await desk.ask("Left for the morning")
    await fail(desk, 0)
    await desk.ask("Call the bank", by=timedelta(), kind=REMINDER, matter_key=f"{REMINDER}:{uuid7()}")
    async with desk.push.work.transaction() as session:
        await note_check_in(session, "routines.wrap", "Your evening wrap", uuid7())
    assert await desk.later() == ["2 things for you"]
    assert desk.device.messages[0]["body"] == "Call the bank\nYour evening wrap"
    assert (await desk.listed())["Backups failed"]["why"] == QUIET

    answered = await desk.close(settled[0], "answer")
    await desk.close(settled[1])
    assert await desk.later(timedelta(hours=12)) == []
    assert await desk.later(TO_MORNING - timedelta(hours=12)) == ["2 things for you"]
    assert desk.device.messages[1]["body"] == "Left for the morning\nBackups failed"
    assert {(await desk.listed())[each]["state"] for each in ("Answered", "Dismissed")} == {"settled"}

    # Open again as the answer is undone: it waits for you as before
    await desk.write("POST", f"activity/{answered['change_set_id']}/undo")
    assert await desk.later() == ["Answered"]


async def test_a_card_dismissed_as_its_notification_goes_out_is_dismissed_and_sends_nothing(
    desk: NotificationDesk, database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The dismissal holds the card, and goes on once the pass waits for it, or is about to send."""
    card = await desk.ask("Dentist?")
    card_held, pass_there = asyncio.Event(), asyncio.Event()
    open_card, send_out = answering.open_card, passing.send_out

    async def hold(*given: Any) -> Any:  # noqa: ANN401 - as it is
        opened = await open_card(*given)
        card_held.set()
        await asyncio.wait_for(pass_there.wait(), 10)
        return opened

    async def send(*given: Any, **more: Any) -> UUID | None:  # noqa: ANN401 - as it is
        pass_there.set()
        return await send_out(*given, **more)

    def waits(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:  # noqa: ANN401 - SQLAlchemy's
        if "FROM decisions" in statement and "FOR KEY SHARE" in statement:
            pass_there.set()

    monkeypatch.setattr(answering, "open_card", hold)
    monkeypatch.setattr(passing, "send_out", send)
    event.listen(database.engine.sync_engine, "before_cursor_execute", waits)
    async with asyncio.timeout(20), asyncio.TaskGroup() as both:
        both.create_task(desk.close(card))
        await card_held.wait()
        reached = both.create_task(desk.later())
    assert reached.result() == []
    assert (await desk.listed())["Dentist?"]["state"] == "settled"


async def test_a_dismissed_matter_comes_back_only_when_its_state_changed(desk: NotificationDesk) -> None:
    card = await desk.ask("The hall is taken", material="Tuesday")
    assert await desk.later() == ["The hall is taken"]
    await desk.close(card)
    await desk.ask("The hall is taken", material="Tuesday")
    assert await desk.later() == []
    await desk.ask("The hall is taken", material="Friday")
    assert await desk.later() == ["The hall is taken"]


async def test_ten_failures_of_one_incident_are_one_notification(desk: NotificationDesk) -> None:
    reached = []
    for attempt in range(10):
        await fail(desk, attempt)
        reached += await desk.later(timedelta(minutes=10))
    assert reached == ["Backups failed"]
    await fail(desk, 0, "second")
    assert await desk.later() == ["Backups failed"]


async def test_less_of_this_holds_from_the_next_one_until_undone(desk: NotificationDesk) -> None:
    await fail(desk, 0)
    assert await desk.later() == ["Backups failed"]
    told = (await desk.listed())["Backups failed"]
    assert desk.device.messages[-1]["less"] == [told["id"]]
    less = await desk.write("POST", "notifications/less", {"notifications": [told["id"]]})
    assert less["value"] == "From now on this waits in the Inbox."
    assert (await desk.listed())["Backups failed"]["can_less"] is False
    (listed,) = await desk.read("notifications/less")
    assert (listed["sort"], listed["name"]) == ("routine:backups.off_site", "The copy of your backups to your bucket")

    await fail(desk, 0, "second")
    await desk.ask("Something else")
    assert await desk.later() == ["Something else"]
    await desk.write("POST", f"activity/{less['change_set_id']}/undo")
    await fail(desk, 0, "third")
    assert await desk.later() == ["Backups failed"]

    # Not on what you asked for
    await desk.ask("Call the bank", kind=REMINDER, matter_key=f"{REMINDER}:{uuid7()}")
    await desk.later()
    reminder = (await desk.listed())["Call the bank"]
    assert reminder["can_less"] is False
    body = {"notifications": [reminder["id"]]}
    refused = await desk.phone.post("/api/notifications/less", json=body, headers=write_headers())
    assert (refused.status_code, refused.json()["error"]) == (409, "less_not_offered")


async def test_less_of_several_at_once_is_said_of_each_and_names_the_check_in(desk: NotificationDesk) -> None:
    await desk.check_in(MONDAY + timedelta(hours=5))
    await fail(desk, 0)
    await desk.ask("Dentist?")
    await desk.ask("Call the bank", kind=REMINDER, matter_key=f"{REMINDER}:{uuid7()}")
    assert await desk.later() == ["3 things for you"]
    (message,) = desk.device.messages
    said = await desk.write("POST", "notifications/less", {"notifications": message["less"]})
    assert said["value"] == "From now on these wait for your check-in, today at 17:00."
    sorts = {each["sort"] for each in await desk.read("notifications/less")}
    assert sorts == {"routine:backups.off_site", f"card:{QUESTION}"}


async def test_the_last_one_of_your_daily_limit_says_what_waits_and_by_when(desk: NotificationDesk) -> None:
    async def three() -> list[str]:
        """An hour of three cards that can't wait, ten minutes apart."""
        reached = []
        for number in range(3):
            await desk.ask(f"Question {number} at {desk.now:%H:%M}", by=timedelta(hours=2))
            reached += await desk.later(timedelta(minutes=10))
        return reached

    assert len(await three()) == 3
    desk.now = MONDAY + timedelta(days=1)
    await desk.run(ChangeSettings(notify_limit=2))
    await desk.ask("Not urgent", by=timedelta(hours=5))
    assert await desk.later() == ["Not urgent"]
    assert "last one" not in desk.device.messages[-1]["body"]
    assert await three() == ["Question 0 at 12:02"]
    # The three of yesterday and the first of today: none is over yet, but only today's has its time ahead
    assert desk.device.messages[-1]["body"].endswith(
        "This is the last one today. 4 more wait in the Inbox, the first by 17:00."
    )
    assert (await desk.listed())["Question 1 at 12:12"]["reason"] == "daily_limit"
    # Yours to have at its time all the same
    await desk.ask("Call the bank", kind=REMINDER, matter_key=f"{REMINDER}:{uuid7()}")
    assert await desk.later() == ["Call the bank"]


async def test_what_can_wait_is_left_for_the_check_in_before_its_time(desk: NotificationDesk) -> None:
    check_in = await desk.check_in(MONDAY + timedelta(hours=5))
    await desk.ask("Before it", by=timedelta(hours=4))
    await desk.ask("After it", by=timedelta(hours=6))
    assert await desk.later() == ["Before it"]
    assert (await desk.listed())["After it"]["why"] == "It can wait for your check-in at 17:00."

    # It had it: the next one comes too late, and it isn't said twice
    desk.now = MONDAY + timedelta(hours=5)
    await desk.checked_in(check_in, MONDAY + timedelta(days=1))
    assert await desk.later(timedelta(minutes=10)) == []
    assert (await desk.listed())["After it"]["reason"] == "told_at_check_in"


async def test_a_check_in_while_a_card_was_closed_did_not_have_it(desk: NotificationDesk) -> None:
    check_in = await desk.check_in(MONDAY + timedelta(hours=3))
    answered = await desk.close(await desk.ask("Dentist?", by=timedelta(hours=5)), "answer")
    desk.now = MONDAY + timedelta(hours=3)
    await desk.checked_in(check_in, MONDAY + timedelta(days=1))
    desk.now += timedelta(minutes=10)
    await desk.write("POST", f"activity/{answered['change_set_id']}/undo")
    assert await desk.later() == ["Dentist?"]


async def test_a_device_with_the_app_in_front_shows_it_there_and_no_other_is_pushed(
    desk: NotificationDesk, settings: JessSettings, database: Database
) -> None:
    async with desk.push.browser() as computer:
        await desk.push.subscribe(computer)
        token, other = (next(iter(each.cookies.values())) for each in (computer, desk.phone))
        said = await computer.put("/api/push/in-front", json={"in_front": True}, headers=write_headers())
        assert said.status_code == 204
        user = desk.push.user
        async with stream(settings, database, user, token) as here, stream(settings, database, user, other) as there:
            for each in (here, there):
                assert (await next_message(each))["event"] == "ready"
            await desk.ask("Dentist?")
            assert await desk.later() == []
            seen = [await next_message(here) for _ in range(3)]
            elsewhere = [await next_message(there) for _ in range(2)]
    (notice,) = [each for each in seen if each["event"] == "notice"]
    shown = json.loads(notice["data"])
    assert (shown["title"], shown["less"]) == ("Dentist?", [(await desk.listed())["Dentist?"]["id"]])
    assert {each["event"] for each in elsewhere} == {"changed"}
    assert desk.push.push.requests == []
    assert len((await desk.listed())["Dentist?"]["shown_on"]) == 1


async def test_with_details_hidden_nothing_of_yours_is_sent_to_the_push_service(desk: NotificationDesk) -> None:
    """Security: what is encrypted holds nothing to read, whoever opens it (D155)."""
    device = (await desk.read("session"))["id"]
    await desk.write("PUT", f"push/devices/{device}/details", {"hidden": True})
    assert await desk.read("push/devices") == [{"id": device, "on": True, "hide_details": True}]
    await desk.run(ChangeSettings(notify_limit=1))
    async with desk.push.browser() as computer:
        shows: Device = await desk.push.subscribe(computer)
        card = await desk.ask("Clinic: move the biopsy?")
        assert card is not None
        assert await desk.later() == ["Jess"]
        assert [each["title"] for each in shows.messages] == ["Clinic: move the biopsy?"]
    (message,) = desk.device.messages
    assert message == {
        "id": message["id"],
        "title": "Jess",
        "body": "Something needs you. This is the last one today.",
        "opens": f"/inbox?open={card.id}",
        "less": [(await desk.listed())["Clinic: move the biopsy?"]["id"]],
    }


async def test_no_sixth_kind_can_be_stored(desk: NotificationDesk) -> None:
    await desk.ask("Dentist?")
    with pytest.raises(IntegrityError, match="ck_notifications_kind"):
        await desk.push.rows("UPDATE notifications SET kind = 'nudge' RETURNING id")
