"""Gmail's automatic reply (features §7b, D207): what you said yes to, never without a card, and after your time off."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7
from zoneinfo import ZoneInfo

import httpx2
import pytest
from sqlalchemy import select

from jess.commands import Actor, execute
from jess.commands.effects.trust import SetTrustRule
from jess.commands.layer import CommandError
from jess.commands.series import clock
from jess.commands.settings import ChangeSettings
from jess.commands.time_off.adding import RecordTimeOff
from jess.commands.time_off.following import Followed, FollowTimeOff
from jess.commands.time_off.rows import When
from jess.db.database import Database
from jess.db.models import ChangeSet
from jess.db.time_off_models import TimeOff
from jess.jobs import Work
from jess.settings import DataSettings, JessSettings
from jess.tools.executor import call_tool
from shared.effect_contract import Level
from shared.sign_in_contract import Provider, connection_name
from tests.brain_desk import data_folder
from tests.conftest import write_headers
from tests.effect_desk import EffectDesk, Things
from tests.fake_openrouter import FakeOpenRouter, calls
from tests.mail_sorting_desk import SortingMail, sorting_mail

# Days that are still to come, whenever the test runs
FIRST = datetime.now(UTC).date() + timedelta(days=10)
LAST, DAY = FIRST + timedelta(days=7), timedelta(days=1)
DAYS = {"first": str(FIRST), "last": str(LAST)}
# One you wrote in Gmail
YOURS = {"enableAutoReply": True, "responseBodyHtml": "<b>Back soon</b>", "responseSubject": "Away"}


def milliseconds(day: date) -> str:
    """Of its first moment."""
    return str(int(datetime(day.year, day.month, day.day, tzinfo=ZoneInfo("Europe/Brussels")).timestamp() * 1000))


def reply(text: str, last: date = LAST) -> dict[str, Any]:
    """What Google has, for everyone who writes."""
    times = {"startTime": milliseconds(FIRST), "endTime": milliseconds(last + DAY)}
    return {"enableAutoReply": True, "responseBodyPlainText": text} | times


@dataclass
class Desk:
    mail: SortingMail
    effects: EffectDesk

    async def ask(self, text: str, tool: str = "mail_auto_reply", **more: Any) -> dict[str, Any]:  # noqa: ANN401
        """In a chat. `text`: what the model writes."""
        self.mail.models.answers = [calls("final_result", text=text)]
        async with self.effects.run("chat", said="Turn on an automatic reply") as held:
            told = (await call_tool(held, tool, DAYS | more)).content
        assert self.mail.models.answers == [], told
        return told

    async def card(self) -> dict[str, Any]:
        (card,) = await self.mail.cards("effects.approve")
        return card

    async def yes(self) -> str:
        await self.mail.answer(await self.card(), approved=True)
        return (await self.effects.carry_out()).state

    async def undo(self) -> httpx2.Response:
        """The last reply that was set."""
        async with self.mail.session() as session:
            query = select(ChangeSet.id).where(ChangeSet.command == "auto_reply.record").order_by(ChangeSet.id.desc())
            change_set_id = (await session.execute(query.limit(1))).scalar_one()
        return await self.mail.jess.api.post(f"/api/activity/{change_set_id}/undo", headers=write_headers())

    async def off(self) -> None:
        """You are off on these days."""
        said = {"effect_id": uuid7(), "calendar_id": "alex@example.com", "event_id": "away", "summary": "Off"}
        days = {"space_id": self.mail.jess.space, "starts_on": FIRST, "ends_on": LAST + DAY}
        async with self.mail.session() as session:
            await execute(session, RecordTimeOff.model_validate(said | days), actor=Actor.YOU)

    async def moves(self, last: date | None, *answers: str) -> None:
        """Your time off ends on another day, or is gone. `answers`: what the model writes."""
        async with self.mail.session() as session:
            row = (await session.execute(select(TimeOff))).scalar_one()
            when = When(starts_on=FIRST, ends_on=last and last + DAY)
            moved = Followed(row_id=row.id, space_id=row.space_id, event_id=row.event_id, when=when)
            followed, ended = ((moved,), ()) if last else ((), (row.id,))
            change = FollowTimeOff(calendar_id=row.calendar_id, followed=followed, ended=ended)
            await execute(session, change, actor=Actor.JESS)
        self.mail.models.answers = [calls("final_result", text=each) for each in answers]
        await self.mail.work()
        assert self.mail.models.answers == []

    @property
    def at_google(self) -> dict[str, Any]:
        return self.mail.box.vacation


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Desk]:
    kept = settings.model_copy(update={"data": DataSettings(root=data_folder(tmp_path))})
    async with sorting_mail(kept, database, user_id, tmp_path, monkeypatch, auto_reply=True) as mail:
        jess = mail.jess
        async with mail.session() as session:
            await execute(session, ChangeSettings(home_time_zone="Europe/Brussels"), actor=Actor.YOU)
        effects = EffectDesk(Work(database, user_id), jess.secrets, Things(), FakeOpenRouter(), jess.space, uuid7())
        yield Desk(mail, effects)


def shown(card: dict[str, Any]) -> dict[str, str]:
    return {each["label"]: each["value"] for each in card["payload"]["facts"]}


async def test_your_yes_sets_what_the_card_shows_and_undo_puts_back_what_was_there(desk: Desk) -> None:
    desk.mail.box.vacation = YOURS

    asked = await desk.ask("I am away.")

    card = await desk.card()
    facts = shown(card)
    assert (asked["asked"]["state"], card["payload"]["title"]) == ("asked", "Turn on an automatic reply")
    assert (facts["From"], facts["Until"]) == (f"{FIRST:%a %d/%m/%y}, 00:00", f"{LAST:%a %d/%m/%y}, 23:59")
    assert facts["Who gets it"] == "Everyone who writes to you"
    assert card["payload"]["quoted"] == "I am away."
    assert desk.at_google == YOURS

    assert await desk.yes() == "done"
    assert desk.at_google == reply("I am away.")

    undone = await desk.undo()
    assert undone.status_code == 200, undone.text
    assert desk.at_google == YOURS


async def test_no_rule_turns_it_on_without_a_card(desk: Desk) -> None:
    connection = connection_name(Provider.GOOGLE, desk.mail.account)
    rule = {"connection": connection, "action": "mail.auto_reply", "space_id": desk.mail.jess.space}
    with pytest.raises(CommandError):
        async with desk.mail.session() as session:
            await execute(session, SetTrustRule.model_validate(rule | {"level": Level.TELL}), actor=Actor.YOU)

    assert (await desk.ask("I am away."))["asked"]["state"] == "asked"
    assert desk.at_google == {}


async def test_shorter_time_off_asks_to_change_it_and_no_answer_leaves_it(desk: Desk) -> None:
    await desk.off()
    await desk.ask("Back after a week.")
    assert await desk.yes() == "done"
    sooner = LAST - timedelta(days=3)

    await desk.moves(sooner, "Back sooner.")
    card = await desk.card()
    assert shown(card)["Until"] == f"{sooner:%a %d/%m/%y}, 23:59"
    assert desk.at_google == reply("Back after a week.")
    # Back to what the reply says: there is nothing to ask
    await desk.moves(LAST)
    assert await desk.mail.cards("effects.approve") == []

    await desk.moves(sooner, "Back sooner.")
    assert await desk.yes() == "done"
    assert desk.at_google == reply("Back sooner.", sooner)
    await desk.moves(None)
    assert (await desk.card())["payload"]["title"] == "Turn off your automatic reply"
    assert await desk.yes() == "done"
    assert "enableAutoReply" not in desk.at_google


async def test_time_off_deleted_once_it_has_begun_asks_to_turn_it_off(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    await desk.off()
    await desk.ask("Back after a week.")
    assert await desk.yes() == "done"

    begun = datetime.now(UTC) + timedelta(days=12)
    monkeypatch.setattr(clock, "now", lambda: begun)
    await desk.moves(None)

    assert (await desk.card())["payload"]["title"] == "Turn off your automatic reply"


async def test_a_reply_set_before_its_time_off_follows_it_and_can_still_be_undone(desk: Desk) -> None:
    desk.mail.box.vacation = YOURS
    await desk.ask("Back after a week.")
    assert await desk.yes() == "done"
    await desk.off()
    assert await desk.mail.cards("effects.approve") == []

    sooner = LAST - timedelta(days=3)
    await desk.moves(sooner, "Back sooner.")
    assert shown(await desk.card())["Until"] == f"{sooner:%a %d/%m/%y}, 23:59"

    undone = await desk.undo()
    assert undone.status_code == 200, undone.text
    assert desk.at_google == YOURS


async def test_what_you_wrote_in_gmail_since_is_on_the_card_and_is_what_changes(desk: Desk) -> None:
    await desk.off()
    await desk.ask("Back after a week.")
    assert await desk.yes() == "done"
    formatted = {"responseBodyPlainText": "", "responseBodyHtml": "<b>Call Sam</b> instead", "responseSubject": "Away"}
    desk.mail.box.vacation = desk.at_google | formatted

    await desk.moves(LAST - timedelta(days=3), "Call Sam instead, back sooner.")

    assert '"Away: Call Sam instead"' in shown(await desk.card())["In Gmail now"]
    assert "Call Sam instead" in str(desk.mail.models.calls[-1].content)


async def test_without_the_permission_you_get_the_text_and_gmails_page(desk: Desk) -> None:
    await desk.mail.choose(on=True, auto_reply=False)

    told = await desk.ask("I am away.")

    assert (told["text"], told["asked"]) == ("I am away.", None)
    assert told["by_hand"]["page"].startswith("https://mail.google.com/mail/")
    assert await desk.mail.cards("effects.approve") == []
