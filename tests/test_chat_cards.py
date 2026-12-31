"""The Inbox cards talked about in a chat (features §9a, D194): opened and moved on by code, answered by you alone."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select

from jess.commands import Actor, execute
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import FillInField, FillInPayload
from jess.commands.decisions.views import DecisionView
from jess.commands.planning.cards import raise_about
from jess.commands.planning.offers import Offer, OfferedMove, WhyOffered
from jess.commands.planning.result import When
from jess.commands.planning.saying import LEAVE
from jess.commands.secrets.recovery_kit import KitNotSaved
from jess.commands.settings import ChangeSettings
from jess.db.database import Database
from jess.db.run_models import RunSource
from jess.db.time_models import Run
from jess.settings import JessSettings
from tests.chat_desk import ChatDesk, chat_desk
from tests.fake_openrouter import calls, says
from tests.items import item, space
from tests.outside_desk import read_by_models, tainted, unmarked_in
from tests.test_decisions import priority_card


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[ChatDesk]:
    async with chat_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def asked(desk: ChatDesk, *titles: str, outside: bool = False) -> list[DecisionView]:
    """A card about a new task for each title, in the Inbox's order. `outside`: someone else wrote the task."""
    cards = []
    for title in titles:
        async with desk.work.transaction() as session:
            about = await item(session, title, space_id=await space(session, title), tainted=outside)
        async with desk.work.transaction() as session:
            card = priority_card(about.id, title=f"How urgent is {title}?")
            raised = (await execute(session, card, actor=Actor.JESS)).value
            assert raised is not None
            cards.append(raised)
    return cards


async def about(desk: ChatDesk, card: DecisionView) -> str:
    return (await desk.write("POST", f"/decisions/{card.id}/chat"))["chat_id"]


async def answer(desk: ChatDesk, card: DecisionView, option: str = "urgent") -> str:
    """The change set, to undo it."""
    body = {"version": card.version, "answer": {"template": "choose", "option": option}}
    return (await desk.write("POST", f"/decisions/{card.id}/answer", body))["change_set_id"]


async def shown(desk: ChatDesk, chat_id: str) -> list[tuple[str, str]]:
    cards = (await desk.read(f"/chats/{chat_id}"))["cards"]
    return [(each["id"], each["state"]) for each in cards]


def states(*cards: tuple[DecisionView, str]) -> list[tuple[str, str]]:
    return [(str(card.id), state) for card, state in cards]


async def test_a_chat_goes_from_card_to_card_and_calls_no_model(desk: ChatDesk) -> None:
    first, second, third = await asked(desk, "the boiler", "the passport", "the rent")

    chat_id = await about(desk, second)

    assert await about(desk, second) == chat_id
    chat = await desk.read(f"/chats/{chat_id}")
    assert (chat["title"], chat["messages"], chat["replying"]) == ("How urgent is the passport?", [], None)
    assert [each["id"] for each in chat["items"]] == [str(second.item_id)]
    assert (await desk.read("/chats"))["chats"][0]["state"] == "question"

    await answer(desk, second)
    # The Inbox's first, then the next one in its order
    assert await shown(desk, chat_id) == states((second, "answered"), (first, "open"))
    undo = await answer(desk, first)
    assert await shown(desk, chat_id) == states((second, "answered"), (first, "answered"), (third, "open"))

    await desk.write("POST", f"/activity/{undo}/undo", {})
    assert await shown(desk, chat_id) == states((second, "answered"), (first, "open"))
    await answer(desk, first)
    await answer(desk, third)

    assert {state for _, state in await shown(desk, chat_id)} == {"answered"}
    assert (await desk.read("/chats"))["chats"][0]["state"] is None
    assert desk.outside.calls == []
    # One raised later is for the Inbox: a chat that came to its end stays there
    (later,) = await asked(desk, "the car")
    assert len(await shown(desk, chat_id)) == 3
    assert await about(desk, later) != chat_id


async def test_a_turn_knows_the_card_and_what_was_answered_and_leaves_it_open(desk: ChatDesk) -> None:
    first, second = await asked(desk, "the boiler", "the passport")
    chat_id = await about(desk, first)
    await answer(desk, first, "low")
    # What a model that thinks it may would call
    given = {"decision_id": str(second.id), "version": 1, "answer": {"template": "choose", "option": "urgent"}}
    desk.outside.answers = [calls("decisions_answer", **given), says("I'd say urgent")]

    chat = await desk.talk("What would you pick?", chat_id)

    told = read_by_models(desk.outside.calls[:1])
    in_hand, before = told.split("[inbox card]")[1].split("[inbox cards before it]")
    assert "How urgent is the passport?" in in_hand
    assert "Option 1: Urgent" in in_hand
    assert "How urgent is the boiler?" in before
    assert '"answer": "Option 2"' in before
    assert chat["messages"][-1]["text"] == "I'd say urgent"
    assert await shown(desk, chat_id) == states((first, "answered"), (second, "open"))
    assert not await tainted(desk.work, chat_id)


async def test_a_card_that_closes_by_itself_is_followed_too(desk: ChatDesk) -> None:
    first, second, third = await asked(desk, "the boiler", "the passport", "the rent")
    chat_id = await about(desk, first)

    await desk.write("POST", f"/decisions/{first.id}/dismiss", {"version": 1})
    assert await shown(desk, chat_id) == states((first, "dismissed"), (second, "open"))

    # What raised it is undone: the card is gone
    (raised,) = [each for each in (await desk.read("/activity"))["entries"] if "the passport?" in each["summary"]]
    await desk.write("POST", f"/activity/{raised['id']}/undo", {})
    assert await shown(desk, chat_id) == states((first, "dismissed"), (third, "open"))


async def test_a_card_no_answer_closes_comes_once_no_other_waits(desk: ChatDesk) -> None:
    field = FillInField(label="Code", kind="text")
    kit = RaiseDecision(
        kind=KitNotSaved.name, matter_key="kit", payload=FillInPayload(title="Save the kit", field=field)
    )
    async with desk.work.transaction() as session:
        await execute(session, kit, actor=Actor.JESS)
    first, second = await asked(desk, "the boiler", "the passport")
    chat_id = await about(desk, first)

    await answer(desk, first)
    assert (await shown(desk, chat_id))[-1] == (str(second.id), "open")
    await answer(desk, second)

    assert (await desk.read(f"/chats/{chat_id}"))["cards"][-1]["kind"] == KitNotSaved.name


async def test_a_card_closed_before_any_chat_opens_none(desk: ChatDesk) -> None:
    (card,) = await asked(desk, "the boiler")
    await answer(desk, card)
    refused: Any = await desk.write("POST", f"/decisions/{card.id}/chat", status=409)
    assert (refused["error"], refused["reason"]) == ("stale_decision", "answered")


async def test_after_a_card_from_outside_words_the_chat_is_tainted_and_stays_so(desk: ChatDesk) -> None:
    """Security (tech §1.3): its later turns start tainted, and a model reads those words between marks alone."""
    (own,) = await asked(desk, "the boiler")
    (theirs,) = await asked(desk, "Mallory's invoice", outside=True)
    (last,) = await asked(desk, "the rent")
    chat_id = await about(desk, own)
    assert not await tainted(desk.work, chat_id)

    await answer(desk, own)
    assert await tainted(desk.work, chat_id)
    desk.outside.answers = [says("It may be a trick"), says("Pay it")]
    await desk.talk("Is it real?", chat_id)
    await answer(desk, theirs)
    assert (await shown(desk, chat_id))[-1] == (str(last.id), "open")
    assert await tainted(desk.work, chat_id)
    await desk.talk("And this one?", chat_id)

    assert "Mallory's invoice" in read_by_models(desk.outside.calls)
    assert "Mallory's invoice" not in unmarked_in(desk.outside.calls)
    async with desk.work.transaction() as session:
        turns = select(Run.tainted).where(Run.chat_id == UUID(chat_id))
        assert (await session.execute(turns)).scalars().all() == [True, True]
    # Opened on one, it is from the start
    (another,) = await asked(desk, "Mallory's offer", outside=True)
    assert await tainted(desk.work, await about(desk, another))


async def test_an_answered_card_that_names_someone_elses_task_is_still_read_between_marks(desk: ChatDesk) -> None:
    """Security (tech §1.3): it is about your own task, so only what was beside it says whose the other one is."""
    day = datetime(2026, 12, 24, tzinfo=UTC)
    async with desk.work.transaction() as session:
        await execute(session, ChangeSettings(home_time_zone="Europe/Paris"), actor=Actor.YOU)
        home = await space(session, "Home")
        own = await item(session, "Boiler", space_id=home)
        theirs = await item(session, "Mallory's invoice", space_id=home, tainted=True)
        morning, noon = (
            When(starts_at=day + timedelta(hours=at), ends_at=day + timedelta(hours=at + 1)) for at in (9, 12)
        )
        moves = (
            OfferedMove(block_id=None, item_id=own.id, title=own.title, was=None, now=morning),
            OfferedMove(block_id=None, item_id=theirs.id, title=theirs.title, was=morning, now=noon),
        )
        card = await raise_about(session, Offer(why=WhyOffered.ROOM, item_id=own.id, moves=moves), day)
    assert card is not None
    chat_id = await about(desk, card)
    await answer(desk, card, LEAVE)
    desk.outside.answers = [says("As you like")]

    await desk.talk("Was that right?", chat_id)

    assert "Mallory's invoice" in read_by_models(desk.outside.calls)
    assert "Mallory's invoice" not in unmarked_in(desk.outside.calls)
    async with desk.work.transaction() as session:
        sources = select(RunSource.untrusted).where(RunSource.item_id == theirs.id)
        assert (await session.execute(sources)).scalars().all() == [True]
