"""What you answer or change of what was sorted (features §5): your word wins, and nothing open is lost."""

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest

from jess.db.database import Database
from jess.settings import JessSettings
from tests.capture_desk import Capturing, capture_desk
from tests.conftest import write_headers
from tests.sorting_desk import MARC, add, inbox, items, review, there, to_plan, write
from tests.sorting_model import asks, found, option, thing


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Capturing]:
    async with capture_desk(settings, database, user_id, tmp_path, monkeypatch) as capturing:
        yield capturing


async def test_your_change_settles_a_question_and_another_is_added_apart(desk: Capturing) -> None:
    paint = await there(desk, "Buy paint")
    answer = found(thing("Buy paint", same_as="I1"), thing("Marc", unclear=["what"], questions=[MARC]))
    capture_id = await add(desk, "Buy paint\nMarc", answer)
    same, marc = (await review(desk, capture_id))["things"]

    path = f"/captures/{capture_id}/things"
    await write(desk, "PATCH", f"{path}/{marc['id']}", {"title": "Lunch with Marc", "estimate_min": 90})
    changed = await write(desk, "PATCH", f"{path}/{same['id']}", {"same_as": None})

    same, marc = changed["things"]
    assert (marc["outcome"], marc["item"]["title"], marc["item"]["state"]) == ("added", "Lunch with Marc", "active")
    assert (same["outcome"], same["item"]["title"]) == ("added", "Buy paint")
    assert same["item"]["id"] != paint
    assert await inbox(desk) == []


async def answer(desk: Capturing, chosen: int) -> None:
    (card,) = await inbox(desk)
    body = {"version": card["version"], "answer": {"template": "choose", "option": str(chosen)}}
    await write(desk, "POST", f"/decisions/{card['id']}/answer", body)


async def project(desk: Capturing, title: str) -> str:
    return await there(desk, title, preset="project")


CALL = {"what": "task", "mode": "call", "due": "2027-01-08", "project": "P1"}


async def test_an_answer_replaces_what_was_read_and_leaves_the_rest(desk: Capturing) -> None:
    house = await project(desk, "House")
    question = asks("What about Marc?", option("Write", mode="email", due="2027-02-02"), option("Call", mode="call"))
    marc = thing("Marc", unclear=["minutes"], questions=[question], **CALL)
    await add(desk, "Marc", found(marc))

    await answer(desk, 0)

    item = (await items(desk))["Marc"]
    assert (item["state"], item["mode"], item["due"], item["parent_id"]) == ("active", "email", "2027-02-02", house)


async def test_a_change_of_what_is_asked_replaces_what_was_read_and_typed(desk: Capturing) -> None:
    house, garden = await project(desk, "House"), await project(desk, "Garden")
    marc = thing("Marc", unclear=["minutes"], questions=[MARC], **CALL)
    capture_id = await add(desk, "Marc", found(marc), project_id=house)
    (seen,) = (await review(desk, capture_id))["things"]

    change = {"mode": None, "due": "2027-02-02", "project_id": garden}
    await write(desk, "PATCH", f"/captures/{capture_id}/things/{seen['id']}", change)

    item = (await items(desk))["Marc"]
    assert (item["mode"], item["due"], item["parent_id"]) == (None, "2027-02-02", garden)


async def test_answering_that_it_is_another_adds_it_under_the_same_title(desk: Capturing) -> None:
    paint = await there(desk, "Buy paint")
    same = asks("Is it the one already there?", option("Yes", same_as="I1"), option("No, another"))
    length = asks("How long?", option("Short", minutes=10), option("Long", minutes=90))
    read = thing("Buy paint", same_as="I1", unclear=["same_as", "minutes"], questions=[same, length])
    capture_id = await add(desk, "buy paint", found(read))

    for title, chosen in (("Is it the one already there?", "1"), ("How long?", "0")):
        (card,) = [each for each in await inbox(desk) if each["payload"]["title"] == title]
        body = {"version": card["version"], "answer": {"template": "choose", "option": chosen}}
        await write(desk, "POST", f"/decisions/{card['id']}/answer", body)

    (seen,) = (await review(desk, capture_id))["things"]
    assert (seen["outcome"], seen["item"]["estimate_min"]) == ("added", 10)
    assert seen["item"]["id"] != paint


async def test_an_answer_that_someone_owes_it_makes_it_wait(desk: Capturing) -> None:
    owes = {"who": "Marc", "what": "The quote"}
    named = asks("Marc?", option("He owes it", what="waiting", waiting=owes), option("Call him", mode="call"))
    unnamed = asks("Marc?", option("He owes it", what="waiting"), option("Call him", mode="call"))
    answers = [found(thing("Marc", unclear=["what"], questions=[each])) for each in (unnamed, named)]
    await add(desk, "Marc", *answers)
    # Not saying who is an answer that doesn't hold
    assert len(desk.desk.outside.calls) == 2

    await answer(desk, 0)
    assert ((await items(desk))["Marc"]["status"], await to_plan(desk)) == ("waiting", set())


async def test_a_change_to_waiting_says_who(desk: Capturing) -> None:
    capture_id = await add(desk, "Marc", found(thing("Marc", unclear=["what"], questions=[MARC])))
    (seen,) = (await review(desk, capture_id))["things"]
    path = f"/api/captures/{capture_id}/things/{seen['id']}"
    refused = await desk.api.patch(path, json={"what": "waiting"}, headers=write_headers())
    assert (refused.status_code, refused.json()["error"]) == (409, "wait_needed")


@pytest.mark.parametrize("ended", ["drop", "complete"])
async def test_an_unclear_item_opened_again_is_asked_about_again(desk: Capturing, ended: str) -> None:
    await add(desk, "Marc", found(thing("Marc", unclear=["what"], questions=[MARC])))
    marc = (await items(desk))["Marc"]["id"]
    await write(desk, "POST", f"/items/{marc}/{ended}", {})
    assert await inbox(desk) == []

    if ended == "drop":
        await write(desk, "POST", f"/items/{marc}/bring-back")
    else:
        await write(desk, "PATCH", f"/items/{marc}", {"status": "not_started"})

    assert [each["item_id"] for each in await inbox(desk)] == [marc]
    await answer(desk, 0)
    assert await to_plan(desk) == {"Call Marc"}


async def test_a_line_sorted_without_its_item_is_a_task_once_brought_back(desk: Capturing) -> None:
    desk.desk.outside.answers = [found(thing("Buy paint"))]
    paint = (await desk.line("Buy paint")).json()["value"]["item_id"]
    await write(desk, "POST", f"/items/{paint}/drop")
    await desk.work()
    await write(desk, "POST", f"/items/{paint}/bring-back")
    assert (await items(desk))["Buy paint"]["state"] == "active"


async def test_undo_all_takes_back_a_question_left_for_later(desk: Capturing) -> None:
    answer = found(thing("Buy paint"), thing("Marc", unclear=["what"], questions=[MARC]))
    capture_id = await add(desk, "Buy paint\nMarc", answer)
    (card,) = await inbox(desk)
    await write(desk, "POST", f"/decisions/{card['id']}/dismiss", {"version": card["version"]})

    undone = await write(desk, "POST", f"/captures/{capture_id}/undo")
    assert (undone["capture"]["state"], await items(desk), await inbox(desk)) == ("undone", {}, [])
