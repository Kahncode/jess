"""Where the cards of effects show: in the chat that asked, with the message they come from (features §9b)."""

from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import select

from jess.chat.changed import read_approvals
from jess.commands.decisions.beside import EffectBeside
from jess.commands.decisions.inbox import read_inbox_beside
from jess.db.chat_models import Chat
from jess.db.database import Database
from jess.jobs import Work
from tests.effect_desk import EffectDesk, effect_desk

MARTA = "marta@example.com"


@pytest.fixture
async def desk(database: Database, user_id: UUID, tmp_path: Path) -> EffectDesk:
    return await effect_desk(Work(database, user_id), tmp_path)


async def test_the_chat_that_asked_shows_the_new_card_and_the_message_it_comes_from(desk: EffectDesk) -> None:
    async with desk.run("chat") as held:
        card = (await desk.want(held, desk.move(guests=(MARTA,)))).card
    assert card is not None
    await desk.answer(card)
    desk.things.edit("Friday")
    await desk.carry_out()

    async with desk.work.transaction() as session:
        chat_id = (await session.execute(select(Chat.id))).scalar_one()
        (again,) = [each for each in await read_approvals(session, chat_id) if each.state == "open"]
        inbox = await read_inbox_beside(session)
        (shown,) = [*inbox.today, *inbox.this_week, *inbox.no_rush]

    assert again.id == shown.id != card.id
    assert isinstance(shown.beside, EffectBeside)
    assert shown.beside.asked is not None
    assert (shown.beside.asked.chat_id, shown.beside.asked.text) == (chat_id, "Move it")
