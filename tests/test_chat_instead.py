"""A no to an approval that says what to do instead is a new instruction to Jess (features §9, D16)."""

from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import update

from jess.commands.effects.your_words import your_words
from jess.commands.runs.leases import finish
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.database import Database
from jess.db.time_models import Run
from jess.settings import JessSettings
from tests.chat_desk import chat_desk
from tests.effect_desk import effect_desk
from tests.fake_openrouter import says


@pytest.mark.parametrize("asked_in_a_chat", [True, False])
async def test_it_is_answered_in_the_chat_that_asked_or_a_new_one(
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    tmp_path: Path,
    asked_in_a_chat: bool,  # noqa: FBT001
) -> None:
    (things := tmp_path / "things").mkdir()
    async with chat_desk(settings, database, user_id, tmp_path) as desk:
        desk.outside.answers = [*([says("Hello")] if asked_in_a_chat else []), says("Friday then")]
        chat = await desk.talk("Hello") if asked_in_a_chat else None
        effects = await effect_desk(desk.work, things, with_model=False)
        async with effects.run(tainted=True) as held:
            async with desk.work.transaction() as session:
                chat_id = chat["id"] if chat else None
                await session.execute(update(Run).where(Run.id == held.id).values(chat_id=chat_id))
            card = (await effects.want(held, effects.move(guests=("marta@example.com",)))).card
            await finish(held, Outcome(result=RunResult.NEEDS_YOU, output="Asked"))
        assert card is not None

        answer = {"template": "approve", "approved": False, "reason": "Make it Friday"}
        path = f"/decisions/{card.id}/answer"
        await desk.write("POST", path, {"version": card.version, "answer": answer})
        await desk.replied()

        chats = [await desk.read(f"/chats/{each['id']}") for each in (await desk.read("/chats"))["chats"]]
        (answered,) = [each for each in chats if any("Make it Friday" in said["text"] for said in each["messages"])]
        assert answered["messages"][-1]["text"] == "Friday then"
        async with desk.work.transaction() as session:
            assert await your_words(session, UUID(answered["messages"][-1]["work"]["run_id"])) == ["Make it Friday"]
        assert (chat is None) or answered["id"] == chat["id"]
