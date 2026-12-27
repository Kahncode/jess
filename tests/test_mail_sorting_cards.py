"""The cards of the sorting (features §14, D134, D144): tasks proposed by thread, the day's mail, and filing."""

from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands import Actor, execute
from jess.commands.learning.trusting import SetTrustRule
from jess.commands.mail_sorting import sorting_run
from jess.commands.mail_sorting.daily import ENOUGH_DAYS
from jess.db.database import Database
from jess.settings import JessSettings
from shared.effect_contract import Level
from shared.sign_in_contract import Provider, connection_name
from tests.mail_sorting_desk import SortingMail, read, sorting_mail, to_do, tomorrow

NEEDED = {"needs_user": True, "calls_for": ["reply"]}
TITLES = "SELECT title FROM items ORDER BY id"


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[SortingMail]:
    async with sorting_mail(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


async def test_the_tasks_of_a_thread_wait_on_one_card_for_your_yes(desk: SortingMail) -> None:
    await desk.receive("The move", thread="move", at=desk.now - timedelta(hours=4))
    await desk.receive("Re: The move", thread="move", at=desk.now - timedelta(hours=3))
    # One character that the database takes in no text
    await desk.wake(read(to_do("Book\0 the van"), to_do("book the van", "Measure the sofa")))

    (card,) = await desk.cards("captures.proposals")
    assert "2 things" in card["payload"]["title"]
    assert list((await desk.run(TITLES)).scalars()) == []

    await desk.answer(card, confirmed=True)
    assert list((await desk.run(TITLES)).scalars()) == ["Book the van", "Measure the sofa"]
    assert (await desk.run("SELECT DISTINCT tainted FROM items")).scalar_one() is True
    counted = await desk.run("SELECT DISTINCT source, answer FROM proposal_answers")
    assert [tuple(each) for each in counted] == [("mail", "accepted")]

    # Answered, the thread asks again only for what is new in it
    await desk.receive("Re: The move", thread="move")
    await desk.wake(read(to_do("Book the van")))
    assert await desk.cards("captures.proposals") == []
    await desk.receive("Re: The move", thread="move")
    await desk.wake(read(to_do("Return the keys", "Pay the deposit")))
    assert len(await desk.cards("captures.proposals")) == 1


async def _a_day(desk: SortingMail, day: int) -> list[dict[str, Any]]:
    """An email comes, is sorted, then the evening comes. The day's card, if there is one."""
    desk.now = tomorrow(12) + timedelta(days=day)
    await desk.receive(f"Day {day}")
    await desk.wake(read(NEEDED))
    desk.now += timedelta(hours=6)
    await desk.wake()
    # The one before ends as this one comes
    return [each for each in await desk.cards("mail.day") if str(desk.now.date()) in each["matter_key"]]


async def test_the_daily_card_shows_two_groups_and_stops_after_enough_days_with_nothing_to_correct(
    desk: SortingMail,
) -> None:
    (card,) = await _a_day(desk, 0)
    assert [each["subject"] for each in card["beside"]["needs_you"]] == ["Day 0"]
    await desk.correct("Day 0", matters=False)
    (card,) = await desk.cards("mail.day")
    assert (card["beside"]["needs_you"], card["beside"]["rest"][0]["subject"]) == ([], "Day 0")
    assert card["beside"]["rest"][0]["corrected"] is False
    assert [each["matters"] for each in card["beside"]["learned"]] == [False]

    for day in range(1, ENOUGH_DAYS + 1):
        assert len(await _a_day(desk, day)) == 1
    assert await _a_day(desk, ENOUGH_DAYS + 1) == []
    kinds = set((await desk.run("SELECT kind FROM decisions")).scalars())
    # Beside it, whether to write the reply each email waits for, and nothing else
    assert kinds == {"mail.day", "effects.approve"}
    assert {each["payload"]["title"] for each in await desk.cards("effects.approve")} == {"Write a reply"}


async def test_stop_asking_ends_the_daily_card(desk: SortingMail) -> None:
    (card,) = await _a_day(desk, 0)
    await desk.answer(card, option="stop")
    assert await _a_day(desk, 1) == []


@pytest.mark.parametrize("on", [True, False])
async def test_archiving_is_asked_once_a_day_and_only_where_the_account_allows_it(  # noqa: PLR0913 - its own desk
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    on: bool,
) -> None:
    async with sorting_mail(settings, database, user_id, tmp_path, monkeypatch, organize=on) as desk:
        for number in range(2):
            await desk.receive(f"Newsletter {number}", at=desk.now - timedelta(hours=5 - number))
        # A model that wants to, whatever it is told
        await desk.wake(read({"archive": True}, {"archive": True}))
        assert len(await desk.cards("effects.approve")) == on
        await desk.receive("Newsletter 2")
        await desk.wake(read({"archive": True}))

        # No second card the same day
        assert len(await desk.cards("effects.approve")) == on
        assert (await desk.run("SELECT count(*) FROM effects")).scalar_one() == 0
        assert all("INBOX" in each["labelIds"] for each in desk.box.messages.values())


async def test_what_a_rule_archives_alone_still_has_its_label_asked_about(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with sorting_mail(settings, database, user_id, tmp_path, monkeypatch, organize=True) as desk:

        async def now(_: object) -> datetime:
            return desk.now

        monkeypatch.setattr(sorting_run, "database_now", now)
        desk.box.add_label("Newsletters")
        name = connection_name(Provider.GOOGLE, desk.account)
        rule = SetTrustRule(connection=name, action="mail.archive", space_id=desk.jess.space, level=Level.TELL)
        async with desk.session() as session:
            await execute(session, rule, actor=Actor.YOU)
        both = {"archive": True, "label": "L1"}

        for number in range(2):
            await desk.receive(f"Newsletter {number}", at=desk.now - timedelta(hours=2 - number))
            await desk.wake(read(both))
        # Archived at once, and one card a day for the label
        assert not any("INBOX" in each["labelIds"] for each in desk.box.messages.values())
        assert len(await desk.cards("effects.approve")) == 1

        desk.now += timedelta(hours=6)
        await desk.wake()
        cards = await desk.cards("effects.approve")
        shown = {fact["value"] for each in cards for fact in each["payload"]["facts"] if fact["label"] == "Email"}
        assert shown == {"Ada Example: Newsletter 0", "Ada Example: Newsletter 1"}
