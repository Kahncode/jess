"""Pictures in a chat (features §18c, tech §5.6): what the model sees of them, what is kept, and that they taint."""

import asyncio
import base64
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.db.database import Database
from jess.settings import JessSettings
from tests.capture_desk import PNG, SHORT
from tests.chat_desk import ChatDesk, chat_desk
from tests.fake_openrouter import LARGE, calls, listed, picked, says

SEES = {"input_modalities": ["text", "image"], "output_modalities": ["text"]}
WHAT_I_SEE = {"media_type": "image/png", "content": base64.b64encode(PNG).decode()}


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[ChatDesk]:
    async with chat_desk(settings, database, user_id, tmp_path) as desk:
        desk.outside.models[0] = listed(LARGE, "0.000004", "0.00002", context_length=200_000, architecture=SEES)
        await desk.write("POST", "/models/places/openrouter/test", {})
        yield desk


async def found(desk: ChatDesk, query: str) -> list[tuple[Any, ...]]:
    async with desk.work.transaction() as session:
        return [tuple(row) for row in (await session.execute(text(query))).all()]


def seen(asked: dict[str, Any]) -> list[str]:
    """The pictures a request to the model carries."""
    parts = [part for each in asked["messages"] if isinstance(each["content"], list) for part in each["content"]]
    return [part["image_url"]["url"] for part in parts if part["type"] == "image_url"]


async def test_a_picture_reaches_the_model_in_each_turn_and_taints_the_chat(desk: ChatDesk) -> None:
    desk.outside.answers = [says("Turn it on there"), says("Then test it again")]

    chat = await desk.talk("I see this", pictures=[WHAT_I_SEE])
    await desk.talk("And now?", chat["id"])

    url = f"data:image/png;base64,{WHAT_I_SEE['content']}"
    first, second = desk.asked(0), desk.asked(1)
    assert (seen(first), seen(second)) == ([url], [url])
    # Byte for byte what was said, so the provider's cache holds, though the picture is kept once
    assert second["messages"][: len(first["messages"])] == first["messages"]
    assert await found(desk, "SELECT tainted FROM runs WHERE chat_id IS NOT NULL ORDER BY id") == [(True,), (True,)]
    assert WHAT_I_SEE["content"] not in str(await found(desk, "SELECT steps FROM messages"))

    ((picture,), *_) = [each["pictures"] for each in chat["messages"]]
    shown = await desk.api.get(f"/api/chats/{chat['id']}/pictures/{picture['id']}")
    assert (shown.content, shown.headers["content-type"]) == (PNG, "image/png")
    assert shown.headers["x-content-type-options"] == "nosniff"
    await desk.write("DELETE", f"/chats/{chat['id']}")
    assert await found(desk, "SELECT id FROM message_pictures") == []


async def test_a_picture_sent_while_it_replies_taints_the_turn_that_reads_it(desk: ChatDesk) -> None:
    gate = asyncio.Event()
    searching = calls("items_search", gate=gate, text="plumber")
    desk.outside.answers = [searching, says("I see it")]
    sent = await desk.say("Find the plumber")
    await asyncio.wait_for(searching.asked.wait(), 10)
    await desk.say("This one", sent["chat_id"], pictures=[WHAT_I_SEE])

    gate.set()
    await desk.replied()

    assert (len(seen(desk.asked(0))), len(seen(desk.asked(1)))) == (0, 1)
    tainted = "SELECT r.tainted, c.tainted FROM runs r JOIN chats c ON c.id = r.chat_id"
    assert await found(desk, tainted) == [(True, True)]


async def test_a_picture_the_model_refuses_does_not_block_the_chat(desk: ChatDesk) -> None:
    desk.outside.answers = [says("I see"), 400, says("Go on"), 503, says("Now I see it")]
    chat = await desk.talk("I see this", pictures=[WHAT_I_SEE])
    refused = await desk.talk("And this", chat["id"], pictures=[WHAT_I_SEE])
    assert refused["messages"][-1]["reason"]["code"] == "request_refused"

    await desk.talk("And now?", chat["id"])
    # One that failed for another reason is sent again
    await desk.talk("This one", chat["id"], pictures=[WHAT_I_SEE])
    await desk.models.wake()
    await desk.talk("Try again", chat["id"])

    assert [len(seen(desk.asked(number))) for number in range(5)] == [1, 2, 0, 1, 1]


async def test_what_no_model_here_can_see_is_refused_and_leaves_nothing(desk: ChatDesk) -> None:
    recording = {"media_type": "audio/webm", "content": base64.b64encode(SHORT).decode()}
    fake = {"media_type": "image/png", "content": base64.b64encode(b"<svg/>").decode()}
    # Models read no HEIC: the request would be refused
    photo = {"media_type": "image/heic", "content": base64.b64encode(b"\0\0\0\x18ftypheic\0\0\0\0").decode()}
    for given in (recording, fake, photo):
        assert (await desk.say_refused(415, pictures=[given])) == "wrong_type"
    # The small one reads text alone
    assert (await desk.say_refused(409, pictures=[WHAT_I_SEE], model=picked("cedar/small").model_dump())) == "no_vision"
    assert (await desk.read("/chats"))["chats"] == []
