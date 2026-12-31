"""Keeping some of what a thread holds, and the way back from a task to its email (features §5b)."""

from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select

from jess.commands.items.common import Owner
from jess.commands.work_offers import look_run
from jess.commands.work_offers.looking import look_for_work
from jess.db.database import Database
from jess.db.models import Space
from jess.settings import JessSettings
from tests.going_through_desk import CARD, Found, add_file, go, label
from tests.items import item
from tests.mail_sorting_desk import SortingMail, sorting_mail
from tests.offers_desk import OFFER, offers, settled


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[SortingMail]:
    async with sorting_mail(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


async def titles(desk: SortingMail) -> list[str]:
    return list((await desk.run("SELECT title FROM items ORDER BY id")).scalars())


async def review(desk: SortingMail) -> dict[str, Any]:
    """The only capture's."""
    capture_id = (await desk.run("SELECT id FROM captures")).scalar_one()
    return (await desk.jess.api.get(f"/api/captures/{capture_id}/review")).json()


async def test_what_you_skip_is_not_added_and_one_undo_takes_back_the_rest(desk: SortingMail) -> None:
    await label(desk, await desk.receive("Notes", "The lamps must be ordered soon.\nPlease paint the door too."))
    await go(desk, Found("lamps must be ordered", "Order the lamps"), Found("paint the door", "Paint"))
    (card,) = await desk.cards(CARD)
    assert (card["payload"]["title"], card["beside"]["source"]) == ('Keep these 2 from "Notes"?', "Notes")
    skipped = (await review(desk))["things"][1]["id"]
    answer = {"template": "confirm", "confirmed": True, "left_out": [skipped]}
    done = await desk.jess.write(f"/api/decisions/{card['id']}/answer", {"version": card["version"], "answer": answer})
    assert done.status_code == 200, done.text
    assert [each["outcome"] for each in (await review(desk))["things"]] == ["added", "skipped"]
    assert await titles(desk) == ["Order the lamps"]
    assert await desk.cards(CARD) == []

    undone = await desk.jess.write(f"/api/activity/{done.json()['change_set_id']}/undo")
    assert undone.is_success, undone.text
    assert await titles(desk) == []
    assert [each["outcome"] for each in (await review(desk))["things"]] == ["proposed", "proposed"]
    assert len(await desk.cards(CARD)) == 1


async def test_a_task_leads_back_to_the_email_it_came_from(desk: SortingMail) -> None:
    email = await desk.receive("The move", "The van must be booked.", thread="move")
    await label(desk, email)
    await go(desk, Found("van must be booked", "Book the van"))
    (card,) = await desk.cards(CARD)
    await desk.answer(card, confirmed=True)
    item_id = (await desk.run("SELECT id FROM items")).scalar_one()
    (said,) = (await desk.jess.api.get(f"/api/items/{item_id}/sources")).json()
    assert (said["name"], said["excerpt"], said["topic"]) == ("The move", "van must be booked", "your_task")
    source = (await desk.jess.api.get(f"/api/sources/{said['source_id']}")).json()
    assert source["link"] == said["link"]
    assert source["link"].startswith("https://mail.google.com/")


async def test_the_card_counts_every_email_of_the_thread_as_it_was_read(desk: SortingMail) -> None:
    first_at, last_at = desk.now - timedelta(days=9), desk.now - timedelta(days=2)
    first = await desk.receive("The move", "The van must be booked.", thread="move", at=first_at)
    await label(desk, await desk.receive("Re: The move", "Which day?", thread="move", at=last_at))
    # Older than the emails Jess keeps
    await desk.run("DELETE FROM emails WHERE external_id = :id", id=first)
    await go(desk, Found("van must be booked", "Book the van"))
    assert await read_of(desk) == (2, first_at, last_at)

    last_at = desk.now - timedelta(hours=1)
    await desk.receive("Re: The move", "Please measure the sofa too.", thread="move", at=last_at)
    await go(desk, Found("measure the sofa", "Measure the sofa"))
    assert await read_of(desk) == (3, first_at, last_at)


async def test_the_card_of_a_file_counts_no_emails(desk: SortingMail) -> None:
    await add_file(desk, "flat.txt", "The van must be booked.", Found("van must be booked", "Book the van"))
    (card,) = await desk.cards(CARD)
    assert (card["beside"]["source"], card["beside"]["read"]) == ("flat.txt", None)


async def read_of(desk: SortingMail) -> tuple[int, datetime, datetime]:
    """The thread, as its only card says it."""
    (card,) = await desk.cards(CARD)
    read = card["beside"]["read"]
    return read["emails"], datetime.fromisoformat(read["first_at"]), datetime.fromisoformat(read["last_at"])


@pytest.mark.parametrize(
    ("option", "tasks", "outcome"),
    [
        ("do", [("Compare the prices", "you")], "added"),
        ("mine", [("Compare the prices", "you")], "added"),
        ("leave", [], "skipped"),
    ],
)
async def test_what_jess_could_do_is_offered_as_work_and_no_task_before_your_yes(
    desk: SortingMail, monkeypatch: pytest.MonkeyPatch, option: str, tasks: list[tuple[str, str]], outcome: str
) -> None:
    monkeypatch.setattr(look_run, "get_settings", lambda: desk.settings)
    await label(desk, await desk.receive("Prices", "Can someone compare the prices?"))
    await go(desk, Found("compare the prices", "Compare the prices", "offer"))
    async with desk.session() as session:
        await look_for_work(session)
    desk.models.answers = [offers("compare the three prices")]
    await desk.work()
    (card,) = await desk.cards(OFFER)
    assert await titles(desk) == []

    await desk.answer(card, option=option)
    assert [tuple(each) for each in await desk.run("SELECT title, owner FROM items")] == tasks
    assert [each["outcome"] for each in (await review(desk))["things"]] == [outcome]
    works = await desk.run("SELECT count(*) FROM item_work WHERE prepares")
    assert works.scalar_one() == (option == "do")


async def test_your_no_to_an_offer_about_a_task_of_yours_is_final_for_that_task(
    desk: SortingMail, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(look_run, "get_settings", lambda: desk.settings)
    async with desk.session() as session:
        home = (await session.scalars(select(Space.id).limit(1))).one()
        task = await item(session, "Compare the prices", owner=Owner.YOU, space_id=home)
    await label(desk, await desk.receive("Prices", "Can someone compare the prices?"))
    await go(desk, Found("compare the prices", "Compare prices", "offer", same_as="Compare the prices"))
    # What the source led to is looked at, and the task isn't yet
    async with desk.session() as session:
        await look_for_work(session)
    desk.models.answers = [offers("compare the three prices")]
    await desk.work()
    (card,) = await desk.cards(OFFER)
    await desk.answer(card, option="leave")

    asked = len(desk.models.calls)
    async with desk.session() as session:
        await settled(session)
    await desk.work()
    assert len(desk.models.calls) == asked
    assert await desk.cards(OFFER) == []
    refused = await desk.run("SELECT item_id, state FROM work_offers")
    assert [tuple(each) for each in refused] == [(task.id, "refused")]
