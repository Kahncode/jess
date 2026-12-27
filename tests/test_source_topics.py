"""A source by its topics (features §5b, §18): what a chat finds in emails and files, and whom each part may go to."""

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID, uuid7

import pytest
from sqlalchemy import insert

from jess.commands import Actor
from jess.commands.effects.emails import ThreadRef
from jess.commands.going_through.starting import go_through, go_through_thread
from jess.commands.items.common import Preset
from jess.commands.layer import ChangeSetRow, recording
from jess.db.capture_models import Capture
from jess.db.database import Database
from jess.db.source_models import SourceRow, SourceSegment
from jess.settings import JessSettings
from jess.tools.executor import call_tool
from tests.agent_run import rows
from tests.going_through_desk import CARD, Found, go
from tests.items import item
from tests.mail_replies_desk import ADA, Replies, replies_desk

MINUTES = "Ada pays 900 a day for the kitchen. Tom pays 700 a day for the garden."


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Replies]:
    async with replies_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


async def thread_of(desk: Replies, email_id: UUID) -> ThreadRef:
    query = "SELECT thread_id FROM emails WHERE id = :id"
    thread_id = (await desk.mail.run(query, id=email_id)).scalar_one()
    return ThreadRef(connection_id=desk.mail.account, thread_id=thread_id)


async def shared_file(desk: Replies, *found: Found, added_to: UUID | None = None) -> UUID:
    """A file about two clients, gone through. `added_to`: the project you gave with it."""
    source_id = uuid7()
    async with desk.mail.session() as session:
        row = {"id": source_id, "user_id": desk.mail.user, "sha256": "a" * 64, "name": "minutes.txt", "state": "ready"}
        await session.execute(insert(SourceRow).values(**row, media_type="text/plain", size_bytes=len(MINUTES)))
        passage = {"id": uuid7(), "user_id": desk.mail.user, "source_id": source_id, "position": 0, "label": ""}
        await session.execute(insert(SourceSegment).values(**passage, start=0, end=len(MINUTES), text=MINUTES))
        if added_to is not None:
            capture = {"id": uuid7(), "user_id": desk.mail.user, "source": "file", "outside": True, "state": "sorted"}
            async with recording(session, ChangeSetRow(actor=Actor.YOU, summary="Added")):
                await session.execute(insert(Capture).values(**capture, source_id=source_id, project_id=added_to))
        await go_through(session, source_id)
    await go(desk.mail, *found)
    return source_id


@pytest.mark.parametrize(("words", "state"), [("kitchen", "done"), ("garden", "asked"), ("day", "asked")])
async def test_a_reply_may_use_the_topic_of_its_client_alone(desk: Replies, words: str, state: str) -> None:
    await desk.effects.allow(ADA, action="mail.send", connection=desk.connection)
    await shared_file(
        desk,
        Found("Ada pays 900", "Ada's rate", "fact", person="Ada"),
        Found("Tom pays 700", "Tom's rate", "fact", person="Tom"),
    )
    email_id = await desk.receive()
    async with desk.chat() as held:
        found = await call_tool(held, "search_sources", {"words": words, "limit": 2})
        assert "pays" in str(found)
        answer = await desk.write(held, "The rate is as agreed.", email_id=str(email_id))
    assert answer["state"] == state
    if state == "asked":
        assert "the file **minutes.txt**" in (await desk.card())["payload"]["warning"]


async def test_the_project_of_what_a_thread_led_to_may_go_to_the_people_in_it(desk: Replies) -> None:
    await desk.effects.allow(ADA, action="mail.send", connection=desk.connection)
    async with desk.mail.session() as session:
        for name, title in (("Kitchen", "Lay the floor"), ("Garden", "Plant the trees")):
            made = await item(session, name, preset=Preset.PROJECT, space_id=desk.effects.space_id)
            await item(session, title, space_id=desk.effects.space_id, parent_id=made.id)
    email_id = await desk.receive()
    async with desk.mail.session() as session:
        await go_through_thread(session, await thread_of(desk, email_id))
    await go(desk.mail, Found("on Monday", "The floor on Monday", same_as="Lay the floor", more={"due": "2099-01-05"}))
    await desk.mail.answer(await desk.card(CARD), confirmed=True)
    await shared_file(
        desk,
        Found("Ada pays 900", "The kitchen's rate", "reference", project="Kitchen"),
        Found("Tom pays 700", "The garden's rate", "reference", project="Garden"),
    )
    states = []
    for words in ("kitchen", "garden"):
        async with desk.chat() as held:
            await call_tool(held, "search_sources", {"words": words, "limit": 1})
            states.append((await desk.write(held, "As agreed.", email_id=str(email_id)))["state"])
    assert states == ["done", "asked"]


async def test_a_chat_answers_from_a_thread_with_the_passage_and_its_link(desk: Replies) -> None:
    email_id = await desk.receive("The oak floor costs 4,000.\nThe tiles come later.")
    ref = await thread_of(desk, email_id)
    async with desk.chat("What did they say about the floor?") as held:
        said = str(await call_tool(held, "search_sources", {"words": "floor"}))
        read = await rows(held.record, "run_sources", held.id)
    assert "The oak floor costs 4,000" in said
    assert "https://mail.google.com/mail/" in said
    assert ref.thread_id in said
    assert "<<outside " in said
    assert [(each["kind"], each["thread_id"]) for each in read] == [("thread", ref.thread_id)]

    # Asked to in a chat, it is gone through. What is found then is a topic of its own
    async with desk.chat("Go through it") as held:
        started = await call_tool(held, "sources_go_through", {"email_id": str(email_id)})
        assert started.content == {"started": True}
    await go(desk.mail, Found("oak floor costs", "The price of the floor", "reference"))
    async with desk.chat("What did they say about the floor?") as held:
        again = str(await call_tool(held, "read_source", {"thread": ref.model_dump(mode="json")}))
        read = await rows(held.record, "run_sources", held.id)
    assert "The tiles come later" in again
    assert {each["kind"] for each in read} == {"source", "thread"}
    # Of the emails, only the excerpt was kept
    kept = await desk.mail.run("SELECT text FROM source_segments")
    assert list(kept.scalars()) == ["oak floor costs"]


async def test_a_thread_can_be_read_on_from_an_excerpt_kept_of_it(desk: Replies) -> None:
    email_id = await desk.receive("The oak floor costs 4,000.\nThe tiles come later.")
    async with desk.mail.session() as session:
        source_id, _ = await go_through_thread(session, await thread_of(desk, email_id))
    await go(
        desk.mail,
        Found("oak floor costs", "The price of the floor", "reference"),
        Found("tiles come later", "The tiles", "reference"),
    )
    async with desk.chat() as held:
        # Stemmed, which the words of the mailbox aren't
        found = (await call_tool(held, "search_sources", {"words": "tile"})).content["passages"]
        (kept,) = [each for each in found if "tiles come later" in each["text"] and "The tiles" not in each["text"]]
        wanted = {"source_id": str(source_id), "from_position": kept["position"]}
        assert "The tiles come later" in str(await call_tool(held, "read_source", wanted))


async def test_the_project_a_file_was_added_with_is_for_the_topics_that_match_none(desk: Replies) -> None:
    made: dict[str, UUID] = {}
    async with desk.mail.session() as session:
        for name in ("Kitchen", "Garden"):
            project = await item(session, name, preset=Preset.PROJECT, space_id=desk.effects.space_id)
            made[name] = project.id
        await item(session, "Pay Tom", space_id=desk.effects.space_id, parent_id=made["Garden"])
    await shared_file(
        desk,
        Found("Tom pays 700", "Tom's rate", same_as="Pay Tom", more={"due": "2099-01-05"}),
        Found("for the garden", "Plant the trees", project="Garden"),
        Found("Ada pays 900", "Bill Ada"),
        added_to=made["Kitchen"],
    )
    await desk.mail.answer(await desk.card(CARD), confirmed=True)
    query = "SELECT i.title, p.title AS project FROM items i JOIN items p ON p.id = i.parent_id"
    where = {row.title: row.project for row in await desk.mail.run(query)}
    assert where == {"Pay Tom": "Garden", "Plant the trees": "Garden", "Bill Ada": "Kitchen"}


async def test_a_mailbox_that_doesnt_answer_still_leaves_the_files(desk: Replies) -> None:
    await shared_file(desk)
    await desk.receive()
    desk.mail.jess.google.switched_off.add("gmail")
    async with desk.chat() as held:
        found = await call_tool(held, "search_sources", {"words": "kitchen"})
    assert "Ada pays 900" in str(found)
    assert found.content["mailboxes_unanswered"] == 1
