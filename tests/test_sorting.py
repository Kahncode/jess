"""Sorting what you add (features §5, tech §3.8; D105, D109): what is clear is added, the rest asked, nothing twice."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands import Actor, execute
from jess.commands.brain.pages import CreatePage
from jess.commands.brain.paths import PageKind
from jess.commands.captures.queueing import queue_sorting
from jess.commands.items.labels import CreateLabel
from jess.db.database import Database
from jess.settings import JessSettings
from tests.capture_desk import Capturing, capture_desk
from tests.sorting_desk import MARC, add, asked, inbox, items, review, there, to_plan, write
from tests.sorting_model import found, thing

FIVE = "Buy paint, call the plumber, the roof guy owes me a quote.\nThe insurance is due on Friday. And Marc."


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Capturing]:
    async with capture_desk(settings, database, user_id, tmp_path, monkeypatch) as capturing:
        yield capturing


async def test_a_note_of_five_things_and_undo_all_takes_back_only_its_own_changes(desk: Capturing) -> None:
    insurance = await there(desk, "Pay the insurance")
    before = await items(desk)
    answer = found(
        thing("Buy paint", minutes=30),
        thing("Call the plumber", mode="call", minutes=10),
        thing("Get the roof quote", what="waiting", waiting={"who": "The roofer", "what": "A quote"}),
        thing("Insurance", due="2027-01-08", same_as="I1"),
        thing("Marc", unclear=["what", "minutes"], questions=[MARC]),
    )

    capture_id = await add(desk, FIVE, answer)

    seen = await review(desk, capture_id)
    assert [each["outcome"] for each in seen["things"]] == ["added", "added", "added", "matched", "asked"]
    assert (seen["things"][3]["item"]["id"], seen["things"][3]["item"]["due"]) == (insurance, "2027-01-08")
    assert [each["payload"]["title"] for each in seen["things"][4]["questions"]] == ["What about Marc?"]
    now = await items(desk)
    assert (now["Get the roof quote"]["status"], now["Marc"]["state"]) == ("waiting", "candidate")
    assert "I1: Pay the insurance" in asked(desk)
    later = await there(desk, "Added since")

    undone = await write(desk, "POST", f"/captures/{capture_id}/undo")

    assert (undone["capture"]["state"], undone["things"], undone["change_set_id"]) == ("undone", [], None)
    left = await items(desk)
    assert left.pop("Added since")["id"] == later
    assert left == before
    assert await inbox(desk) == []
    # Its words aren't lost: they are listed, to sort again or delete
    assert [each["id"] for each in (await desk.api.get("/api/captures")).json()] == [capture_id]


async def test_an_unclear_item_is_never_planned_until_you_answer(desk: Capturing) -> None:
    capture_id = await add(desk, "Marc", found(thing("Marc", unclear=["what"], questions=[MARC])))
    (card,) = await inbox(desk)
    assert (card["beside"]["capture_id"], card["beside"]["said"]) == (capture_id, ["Marc"])
    assert await to_plan(desk) == set()

    await write(desk, "POST", f"/decisions/{card['id']}/dismiss", {"version": card["version"]})
    (card,) = await inbox(desk)
    assert (card["state"], card["decide_by"]) == ("open", None)
    # Nor in the weeks after the time to answer
    assert await to_plan(desk, datetime.now(UTC).date() + timedelta(days=30)) == set()

    answer = {"template": "choose", "option": "0"}
    await write(desk, "POST", f"/decisions/{card['id']}/answer", {"version": card["version"], "answer": answer})
    (item,) = (await items(desk)).values()
    assert (item["title"], item["state"], item["mode"], item["estimate_min"]) == ("Call Marc", "active", "call", 15)
    assert (await to_plan(desk), await inbox(desk)) == ({"Call Marc"}, [])


async def test_what_you_typed_as_a_shortcut_survives_another_reading(desk: Capturing) -> None:
    mine = await there(desk, "House", preset="project")
    await there(desk, "Garden", preset="project")
    async with desk.desk.database.transaction(user_id=desk.desk.user) as session:
        label = (await execute(session, CreateLabel(name="Home"), actor=Actor.YOU)).value.id
    # The newest project comes first: P1 is Garden
    answer = found(thing("Buy green paint", project="P1", minutes=20))

    capture_id = await add(
        desk, "buy paint", answer, project_id=mine, priority="high", label_ids=[str(label)], space_id=desk.space
    )

    (seen,) = (await review(desk, capture_id))["things"]
    item = seen["item"]
    assert (item["title"], item["parent_id"], item["priority"]) == ("Buy green paint", mine, "high")
    assert [each["name"] for each in item["labels"]] == ["Home"]


async def test_a_project_you_typed_moves_the_task_already_there(desk: Capturing) -> None:
    house = await there(desk, "House", preset="project")
    paint = await there(desk, "Buy paint")
    capture_id = await add(desk, "buy paint", found(thing("Buy paint", same_as="I1")), project_id=house)
    (seen,) = (await review(desk, capture_id))["things"]
    assert (seen["outcome"], seen["item"]["id"], seen["item"]["parent_id"]) == ("matched", paint, house)


@pytest.mark.parametrize("known", [True, False], ids=["the model says so", "only the title says so"])
async def test_the_same_thing_twice_is_one_item(desk: Capturing, *, known: bool) -> None:
    paint = await there(desk, "Buy paint", estimate_min=30)
    again = await add(desk, "buy PAINT", found(thing("Buy paint!", minutes=45, same_as="I1" if known else None)))
    async with desk.desk.database.transaction(user_id=desk.desk.user) as session:
        await queue_sorting(session, UUID(again))
    await desk.work()

    (seen,) = (await review(desk, again))["things"]
    assert (seen["outcome"], seen["item"]["id"], seen["item"]["estimate_min"]) == ("matched", paint, 30)
    assert (await items(desk)).keys() == {"Buy paint"}
    assert len(desk.desk.outside.calls) == 1


async def test_two_lines_that_say_the_same_at_once_add_one(desk: Capturing) -> None:
    desk.desk.outside.answers = [found(thing("Buy paint")) for _ in range(6)]
    await asyncio.gather(desk.line("Buy paint"), desk.line("buy some paint"))
    await desk.work()
    assert [each["state"] for each in (await items(desk)).values()] == ["active"]


async def test_an_answer_that_never_holds_leaves_your_words_in_the_inbox(desk: Capturing) -> None:
    # Unsure of what it is, and asks nothing; then a project nobody gave
    broken = [found(thing("Marc", unclear=["what"])), found(thing("Marc", project="P9"))]
    capture_id = await add(desk, "Marc about the thing", *broken)

    assert len(desk.desk.outside.calls) == 2
    (seen,) = (await review(desk, capture_id))["things"]
    assert (seen["outcome"], seen["item"]["title"], seen["item"]["state"]) == (
        "unsorted",
        "Marc about the thing",
        "candidate",
    )
    (card,) = await inbox(desk)
    assert (card["item_id"], await to_plan(desk)) == (seen["item"]["id"], set())
    drop = {"version": card["version"], "answer": {"template": "choose", "option": "2"}}
    await write(desk, "POST", f"/decisions/{card['id']}/answer", drop)
    assert (await items(desk), await inbox(desk)) == ({}, [])


async def test_a_model_that_fails_leaves_it_listed_and_is_tried_again(desk: Capturing) -> None:
    capture_id = await add(desk, "Buy paint", 503)
    (kept,) = (await desk.api.get("/api/captures")).json()
    assert (kept["id"], kept["state"], kept["failure"]) == (capture_id, "to_sort", "models_rest")
    assert datetime.fromisoformat(kept["next_try_at"]) > datetime.now(UTC) + timedelta(seconds=10)

    await desk.desk.wake()
    desk.desk.outside.answers = [found(thing("Buy paint"))]
    await write(desk, "POST", f"/captures/{capture_id}/try")
    await desk.work()
    assert (await desk.api.get("/api/captures")).json() == []
    assert (await items(desk))["Buy paint"]["state"] == "active"


async def test_every_item_ends_planned_parked_or_in_the_inbox(desk: Capturing) -> None:
    """The invariant of features §5, over every kind of thing there is."""
    boiler = await there(desk, "Boiler", preset="project")
    answer = found(
        thing("Paint the kitchen", new_project="Kitchen", minutes=60),
        thing("Buy a brush", new_project="Kitchen"),
        thing("Cellar", what="project"),
        thing("Learn the cello", what="someday"),
        thing("It is a Contoso", what="note", project="P1", notes="Serial 123"),
        thing("The code is on the door", what="note"),
        thing("Get the keys", what="waiting", waiting={"who": "Ada", "what": "The keys"}),
        thing("Marc", unclear=["what"], questions=[MARC]),
        thing("Nice weather", what="nothing"),
    )
    capture_id = await add(desk, "a\nlong\nnote", answer)

    outcomes = [each["outcome"] for each in (await review(desk, capture_id))["things"]]
    assert outcomes == ["added"] * 4 + ["matched", "added", "added", "asked", "nothing"]
    now = await items(desk)
    kitchen = now["Kitchen"]
    assert {now[each]["parent_id"] for each in ("Paint the kitchen", "Buy a brush")} == {kitchen["id"]}
    assert (await desk.api.get(f"/api/items/{boiler}")).json()["body"] == "It is a Contoso\n\nSerial 123"
    in_inbox = {each["item_id"] for each in await inbox(desk)}
    planned = await to_plan(desk)
    lost = [
        title
        for title, each in now.items()
        if title not in planned
        and each["status"] not in {"paused", "waiting"}
        and each["preset"] != "project"
        and each["id"] not in in_inbox
    ]
    assert lost == []
    assert {title for title, each in now.items() if each["status"] == "paused"} == {
        "Learn the cello",
        "The code is on the door",
    }


async def test_a_name_you_know_is_linked_and_only_a_call_needs_to_reach_them(desk: Capturing) -> None:
    async with desk.desk.database.transaction(user_id=desk.desk.user) as session:
        for name in ("Marta", "Tom", "Alex Smith", "Alex Jones"):
            await execute(session, CreatePage(kind=PageKind.PERSON, name=name), actor=Actor.YOU)
    words = "Call Marta, buy a present for Tom, call Alex and write to Nadia"
    answer = found(
        thing("Call Marta", mode="call", minutes=10, people=["Marta"], needs_to_reach=True),
        thing("Buy a present for Tom", minutes=30, people=["Tom"]),
        # A name two people have, and one nobody has
        thing("Call Alex", mode="call", minutes=10, people=["Alex"], needs_to_reach=True),
        thing("Write to Nadia", mode="email", minutes=10, people=["Nadia"]),
    )

    await add(desk, words, answer)

    async def with_whom(title: str) -> tuple[list[str], bool]:
        read = (await desk.api.get(f"/api/items/{there[title]['id']}")).json()
        return [each["name"] for each in read["people"]], read["reach_people"]

    there = await items(desk)
    assert {title: await with_whom(title) for title in there} == {
        "Call Marta": (["Marta"], True),
        "Buy a present for Tom": (["Tom"], False),
        "Call Alex": ([], False),
        "Write to Nadia": ([], False),
    }
    # Whom you know stays here: the model gets the names you said alone
    assert "Jones" not in asked(desk)
