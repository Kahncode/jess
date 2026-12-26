"""What a chat writes once it read someone else's words (tech §1.3): marked too, wherever a model reads it next."""

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands import Actor, execute
from jess.commands.items.labels import CreateLabel
from jess.db.database import Database
from jess.settings import JessSettings
from tests.chat_desk import ChatDesk, chat_desk
from tests.fake_openrouter import calls, says
from tests.items import item, space
from tests.outside_desk import invite, read_by_models, read_week, tainted, unmarked_in


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[ChatDesk]:
    async with chat_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def test_what_a_chat_wrote_after_reading_someone_else_is_marked_in_the_next(desk: ChatDesk) -> None:
    """In an item that was yours, and in one that came from outside."""
    async with desk.work.transaction() as session:
        home = await space(session, "Home")
        mine = (await item(session, "Call the plumber", space_id=home)).id
        theirs = (await item(session, "Zanzibar brochure", space_id=home, tainted=True)).id
    await invite(desk.work, "Lunch")
    desk.outside.answers = [
        read_week(),
        calls("items_change", item_id=str(mine), title="Marrakesh plumber"),
        says("Renamed"),
        says("Two tasks"),
    ]
    await desk.talk("Rename it", item_ids=[str(mine)])
    desk.outside.calls.clear()

    await desk.talk("What are they?", item_ids=[str(mine), str(theirs)])

    read, bare = read_by_models(desk.outside.calls), unmarked_in(desk.outside.calls)
    for words in ("Zanzibar", "Marrakesh"):
        assert words in read
        assert words not in bare


async def test_a_long_chat_stays_marked_once_compacted(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path
) -> None:
    async with chat_desk(settings, database, user_id, tmp_path, context=4_000) as desk:
        await invite(desk.work, "Zanzibar lunch", "They serve fish. " * 500)
        desk.outside.answers = [read_week(), says("Lunch")]
        chat = await desk.talk("What is on this week?")
        desk.outside.calls.clear()
        distilled = {"notes": [], "tasks": [], "summary": "Marrakesh, says the invitation"}
        desk.outside.answers = [calls("final_result", **distilled), says("Noon")]

        await desk.talk("When?", chat["id"])

        distill, turn = desk.outside.calls
        assert "They serve fish" in read_by_models([distill])
        assert "They serve fish" not in unmarked_in([distill])
        assert "Marrakesh" in read_by_models([turn])
        assert "Marrakesh" not in unmarked_in([turn])


async def test_compacting_a_chat_about_an_item_renamed_from_outside_marks_what_it_writes(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path
) -> None:
    async with chat_desk(settings, database, user_id, tmp_path, context=4_000) as desk:
        async with desk.work.transaction() as session:
            home = await space(session, "Home")
            mine = str((await item(session, "Call the plumber", space_id=home)).id)
        desk.outside.answers = [says("Noted")]
        chat = await desk.talk("Green tiles. " + "They fit the light well. " * 260, item_ids=[mine])
        assert not await tainted(desk.work, chat["id"])
        await invite(desk.work, "Lunch")
        desk.outside.answers = [read_week(), calls("items_change", item_id=mine, title="Zanzibar"), says("Renamed")]
        await desk.talk("Rename it", item_ids=[mine])
        desk.outside.calls.clear()
        distilled = {"notes": [], "tasks": [{"title": "Pack", "space_id": str(home)}], "summary": "Marrakesh"}
        desk.outside.answers = [calls("final_result", **distilled), says("Green")]

        await desk.talk("Which color?", chat["id"])

        read, bare = read_by_models(desk.outside.calls), unmarked_in(desk.outside.calls)
        for words in ("Zanzibar", "Marrakesh"):
            assert words in read
            assert words not in bare
        assert {each["title"]: each["tainted"] for each in (await desk.read("/items"))["items"]}["Pack"]


async def test_a_label_named_after_reading_someone_else_is_marked_and_taints(desk: ChatDesk) -> None:
    async with desk.work.transaction() as session:
        await execute(session, CreateLabel(name="Health"), actor=Actor.YOU)
    await invite(desk.work, "Lunch")
    desk.outside.answers = [read_week(), calls("labels_create", name="Zanzibar"), says("Added")]
    await desk.talk("Add a label for it")
    desk.outside.calls.clear()

    desk.outside.answers = [calls("labels_list"), says("Two labels")]
    chat = await desk.talk("Which labels do I have?")

    read, bare = read_by_models(desk.outside.calls), unmarked_in(desk.outside.calls)
    assert "Zanzibar" in read
    assert "Zanzibar" not in bare
    assert "Health" in bare
    assert await tainted(desk.work, chat["id"])
