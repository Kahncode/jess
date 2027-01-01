"""Work Jess offers on your tasks, and what it learns it may take (features §9, tech §2.6)."""

from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.commands.briefing.began import began
from jess.commands.item_work.commands import StartWork
from jess.commands.items.change import ChangeItem
from jess.commands.items.common import Owner
from jess.commands.items.lifecycle import Complete
from jess.commands.items.structure import MoveToSpace
from jess.commands.routines.kinds import NoSettings
from jess.commands.series import clock
from jess.commands.spaces import RemoveSpace
from jess.commands.work_offers import look_run
from jess.commands.work_offers.looking import look_for_work
from jess.commands.work_offers.offering import MOST_OPEN
from jess.db.database import Database
from jess.settings import JessSettings
from tests.agent_keys_desk import as_agent, make_key, once
from tests.chat_desk import ChatDesk
from tests.offers_desk import (
    ALLOW,
    levels,
    looked,
    new_space,
    nothing,
    offered,
    offers,
    say,
    settled,
    without_a_model,
    works,
    yours,
)
from tests.task_desk import do, ends, given
from tests.work_desk import answer, found, work, work_desk

FIVE = ("Renew the car insurance", "Pick a phone plan", "Buy a desk", "Get a new bike", "Replace the boiler")


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[ChatDesk]:
    async with work_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        reached = desk.settings.model_copy(update={"data": settings.data})
        monkeypatch.setattr(look_run, "get_settings", lambda: reached)
        yield desk


async def answered(desk: ChatDesk, home: UUID, yeses: str, titles: tuple[str, ...] = FIVE) -> None:
    """One task after the other, each with an offer of the same kind, and what you said to it: "yyn"."""
    for title, yes in zip(titles, yeses, strict=False):
        item_id = await without_a_model(desk, title, home)
        await say(desk, "do" if yes == "y" else "leave")
        # Done by you meanwhile, so that no work is left to do
        await do(desk, Complete(item_id=item_id))
    await work(desk)


async def test_one_task_gets_one_offer_another_none_and_neither_is_looked_at_again(desk: ChatDesk) -> None:
    home = await new_space(desk, "Home")
    await yours(desk, "Renew the car insurance", home, offers())
    bank = await yours(desk, "Call the bank", home, nothing())
    (card,) = await offered(desk)
    assert card["payload"]["title"] == "Should I compare three insurers?"
    assert "I'd still ask before I sign or pay for anything" in card["payload"]["line"]
    assert card["payload"]["tick"] == "Don't ask again to compare offers, in Home"
    (shown,) = (await desk.read("/decisions"))["no_rush"]
    beside = shown["beside"]
    assert (beside["task"]["title"], beside["task"]["space"]) == ("Renew the car insurance", "Home")
    assert (beside["does"], beside["asks_before"]) == ("compare three insurers", "sign or pay for anything")
    asked = len(desk.outside.calls)

    await do(desk, ChangeItem(item_id=bank, estimate_min=15))
    await looked(desk)
    assert len(desk.outside.calls) == asked == 2
    assert await found(desk, "SELECT count(*) FROM notifications") == [(0,)]

    # Changed, it is another state: looked at once more
    desk.outside.answers = [nothing()]
    await do(desk, ChangeItem(item_id=bank, title="Call the bank about the loan"))
    await looked(desk)
    assert len(desk.outside.calls) == 3
    assert [each["id"] for each in await offered(desk)] == [card["id"]]


async def test_a_yes_starts_the_work_and_the_task_stays_yours(desk: ChatDesk) -> None:
    home = await new_space(desk, "Home")
    await yours(desk, "Renew the car insurance", home, offers())
    desk.outside.answers = [ends("done", "Three insurers")]
    await say(desk, "do")
    assert await works(desk) == [("Renew the car insurance", "you", True, "Compare three insurers")]
    assert await offered(desk) == []
    assert await levels(desk) == []

    # Undone, the offer is there again, and the work is let go
    ((set_id,),) = await found(desk, "SELECT id FROM change_sets WHERE command = 'decisions.answer' ORDER BY id DESC")
    await desk.write("POST", f"/activity/{set_id}/undo")
    assert len(await offered(desk)) == 1
    assert await found(desk, "SELECT state, let_go FROM item_work") == [("ended", True)]


@pytest.mark.parametrize("option", ["mine", "leave"])
async def test_what_you_said_no_to_is_never_offered_again_reworded_or_not(desk: ChatDesk, option: str) -> None:
    home = await new_space(desk, "Home")
    item_id = await yours(desk, "Renew the car insurance", home, offers())
    await say(desk, option)
    asked = len(desk.outside.calls)

    desk.outside.answers = [offers("find a cheaper insurer")]
    await do(desk, ChangeItem(item_id=item_id, title="Get a better car insurance"))
    await looked(desk)
    assert len(desk.outside.calls) == asked
    assert await offered(desk) == []


async def test_five_yeses_in_a_row_bring_one_offer_to_stop_asking(desk: ChatDesk) -> None:
    home = await new_space(desk, "Home")
    await answered(desk, home, "yyyy")
    assert await offered(desk, ALLOW) == []
    await answered(desk, home, "y", FIVE[4:])
    (card,) = await offered(desk, ALLOW)
    (shown,) = [each for each in (await desk.read("/decisions"))["no_rush"] if each["id"] == card["id"]]
    beside = shown["beside"]
    assert (beside["does"], beside["space"], beside["yeses"]) == ("compare offers", "Home", 5)
    assert [each["title"] for each in beside["answers"]] == list(reversed(FIVE))
    assert await levels(desk) == []

    await answer(desk, card, confirmed=False)
    await answered(desk, home, "y", ("Choose a printer",))
    assert await offered(desk, ALLOW) == []
    assert await levels(desk) == []


async def test_once_allowed_the_next_of_its_kind_starts_by_itself_in_its_space_alone(desk: ChatDesk) -> None:
    home, office = await new_space(desk, "Home"), await new_space(desk, "Office")
    await answered(desk, home, "yyyyy")
    (card,) = await offered(desk, ALLOW)
    await answer(desk, card, confirmed=True)
    assert [(space, level) for _, space, level in await levels(desk)] == [(home, "tell")]

    await without_a_model(desk, "Choose a printer", home, "compare printers")
    await without_a_model(desk, "Choose a scanner", office, "compare scanners")
    assert (await works(desk))[-1] == ("Choose a printer", "you", True, "Compare printers")
    assert [each["payload"]["title"] for each in await offered(desk)] == ["Should I compare scanners?"]

    # It is told in the wrap and in Activity, with Undo
    async with desk.work.transaction() as session:
        (row,) = await began(session, NoSettings(), clock.now())
    assert (row.text, row.note) == ("Choose a printer", "Started by me: compare printers")
    entry = next(each for each in (await desk.read("/activity"))["entries"] if each["id"] == str(row.undo))
    assert "Started to compare printers" in entry["summary"]
    await desk.write("POST", f"/activity/{row.undo}/undo")
    async with desk.work.transaction() as session:
        await settled(session)
        assert await began(session, NoSettings(), clock.now()) == []
    assert await found(desk, "SELECT state FROM item_work ORDER BY id DESC LIMIT 1") == [("ended",)]


async def test_a_no_among_five_starts_the_count_again_and_the_kind_is_offered_less(
    desk: ChatDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = await new_space(desk, "Home")
    await answered(desk, home, "yyn")
    await without_a_model(desk, FIVE[3], home)
    assert await offered(desk) == []

    # Three days later it is offered again
    now = clock.now()
    monkeypatch.setattr(clock, "now", lambda: now + timedelta(days=3, hours=1))
    await answered(desk, home, "yy", FIVE[3:])
    assert await offered(desk, ALLOW) == []


async def test_a_correction_counts_as_a_no(desk: ChatDesk) -> None:
    home = await new_space(desk, "Home")
    item_id = await without_a_model(desk, FIVE[0], home)
    await say(desk, "do")
    await do(desk, StartWork(item_id=item_id, said="I asked for three", not_right=True))
    await without_a_model(desk, FIVE[1], home)
    assert await offered(desk) == []


async def test_the_tick_allows_the_kind_at_once(desk: ChatDesk) -> None:
    home = await new_space(desk, "Home")
    await without_a_model(desk, FIVE[0], home)
    await say(desk, "do", dont_ask_again=True)
    ((action, space_id, level),) = await levels(desk)
    assert (space_id, level) == (home, "tell")
    (own,) = await desk.read("/trust")
    (kind,) = [each for each in own["actions"] if each["action"] == action]
    assert (kind["does"], kind["ceiling"], kind["space_id"]) == ("compare offers", "tell", str(home))


async def test_a_few_offers_are_open_at_once_and_the_next_waits_for_room(desk: ChatDesk) -> None:
    home = await new_space(desk, "Home")
    for title in FIVE:
        await without_a_model(desk, title, home)
    cards = await offered(desk)
    assert len(cards) == MOST_OPEN < len(FIVE)
    await answer(desk, cards[0], option="do")
    async with desk.work.transaction() as session:
        await look_for_work(session)
    assert len(await offered(desk)) == MOST_OPEN


@pytest.mark.parametrize("change", ["space", "words"])
async def test_an_offer_that_waited_never_begins_for_a_task_that_changed(desk: ChatDesk, change: str) -> None:
    home, office = await new_space(desk, "Home"), await new_space(desk, "Office")
    for title in FIVE[:MOST_OPEN]:
        await without_a_model(desk, title, home)
    waiting = await without_a_model(desk, FIVE[3], home)
    moved, reworded = MoveToSpace(item_id=waiting, space_id=office), ChangeItem(item_id=waiting, title="Sell the bike")
    await do(desk, moved if change == "space" else reworded)
    await answer(desk, (await offered(desk))[0], option="do", dont_ask_again=True)
    async with desk.work.transaction() as session:
        await look_for_work(session)
    # The others of its kind, at Home and as they were, may
    begun = await found(desk, "SELECT item_id FROM work_offers WHERE state IN ('began', 'accepted')")
    assert begun
    assert (waiting,) not in begun


async def test_work_you_undid_never_begins_again_reworded_or_not(desk: ChatDesk) -> None:
    home = await new_space(desk, "Home")
    await without_a_model(desk, FIVE[0], home)
    await say(desk, "do", dont_ask_again=True)
    item_id = await without_a_model(desk, "Pick a phone plan", home)
    ((set_id,),) = await found(desk, "SELECT id FROM change_sets WHERE command = 'work.offer' ORDER BY id DESC LIMIT 1")
    await desk.write("POST", f"/activity/{set_id}/undo")

    desk.outside.answers = [offers("compare cheap plans")]
    await do(desk, ChangeItem(item_id=item_id, title="Pick a cheap phone plan"))
    await looked(desk)
    assert await found(desk, f"SELECT id FROM item_work WHERE item_id = '{item_id}' AND state <> 'ended'") == []  # noqa: S608
    assert await found(desk, f"SELECT state FROM work_offers WHERE item_id = '{item_id}'") == [("withdrawn",)]  # noqa: S608


async def test_an_offer_goes_when_an_agent_finished_its_task(desk: ChatDesk) -> None:
    """The agent can't read the offer, so the worker's next pass closes it, and no answer reopens the task meanwhile."""
    home = await new_space(desk, "Home")
    item_id = await without_a_model(desk, FIVE[0], home)
    (card,) = await offered(desk)
    key = await make_key(desk.api, home, can_update=True)
    async with as_agent(desk.app, key["secret"]) as agent:
        finished = await agent.post(f"/api/agent/items/{item_id}/done", headers=once())
    assert finished.is_success, finished.text
    yes = {"version": card["version"], "answer": {"template": "choose", "option": "do"}}
    await desk.write("POST", f"/decisions/{card['id']}/answer", yes, status=409)
    async with desk.work.transaction() as session:
        await look_for_work(session)
    assert await offered(desk) == []
    assert await found(desk, "SELECT status FROM items") == [("done",)]


async def test_an_offer_goes_with_its_task_and_with_its_space(desk: ChatDesk) -> None:
    home, office = await new_space(desk, "Home"), await new_space(desk, "Office")
    item_id = await without_a_model(desk, FIVE[0], home)
    await do(desk, ChangeItem(item_id=item_id, owner=Owner.JESS))
    assert await offered(desk) == []

    await without_a_model(desk, FIVE[1], home)
    await do(desk, RemoveSpace(space_id=home, move_to_space_id=office))
    assert await offered(desk) == []
    assert await found(desk, "SELECT name FROM work_kinds") == []


async def test_an_offer_goes_once_the_tasks_new_words_have_none(desk: ChatDesk) -> None:
    home = await new_space(desk, "Home")
    item_id = await yours(desk, FIVE[0], home, offers())
    assert len(await offered(desk)) == 1
    desk.outside.answers = [nothing()]
    await do(desk, ChangeItem(item_id=item_id, title="Call the insurer"))
    await looked(desk)
    assert await offered(desk) == []


async def test_a_look_that_failed_is_tried_again_later(desk: ChatDesk) -> None:
    home = await new_space(desk, "Home")
    await yours(desk, FIVE[0], home, 500)
    assert await offered(desk) == []
    await looked(desk)
    assert await found(desk, "SELECT tries, again_at > now() FROM work_looks") == [(1, True)]
    async with desk.work.transaction() as session:
        await session.execute(text("UPDATE work_looks SET again_at = now()"))
    desk.outside.answers = [offers()]
    await looked(desk)
    assert len(await offered(desk)) == 1


async def test_nothing_is_offered_on_what_jess_is_on_already(desk: ChatDesk) -> None:
    await given(desk, "Find three gyms")
    desk.outside.answers = [ends("done", "Three gyms")]
    await looked(desk)
    assert len(desk.outside.calls) == 1
    assert await found(desk, "SELECT id FROM work_looks") == []
