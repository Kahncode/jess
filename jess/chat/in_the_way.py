"""
The chat about what is in the way of a task (features §12, D159), opened by your answer to the card that asks.

It is on the task, so a turn reads all there is about it, and it opens with your answer and the times that passed. The
words around your tap are code's: no fact is "you said" by them (`own_words` is empty), and nothing is allowed by them.
"""

from uuid import UUID, uuid7

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.chat.store import add_message, link_items, lock_chat, open_turn, touch
from jess.commands.decisions.templates import ANSWER, ChooseAnswer
from jess.commands.decisions.views import DecisionState, get_decision
from jess.commands.planning.in_the_way import ANSWERS, KIND
from jess.commands.series.engine import home_zone
from jess.db.chat_models import Chat
from jess.db.item_models import Item
from jess.db.passed_models import PassedTime
from jess.db.user import require_user
from jess.outside.markers import marked, new_mark

_TITLE_LENGTH = 200
# The last times it says
_MOST_TIMES = 5


class OpenedChat(BaseModel):
    chat_id: UUID
    # Its first turn, to start once this is committed
    run_id: UUID | None


async def open_in_the_way(session: AsyncSession, decision_id: UUID) -> OpenedChat | None:
    """None: the card isn't that one, or isn't answered."""
    card = await get_decision(session, decision_id)
    if card.kind != KIND or card.state != DecisionState.ANSWERED or card.item_id is None:
        return None
    answer = ANSWER.validate_python(card.answer)
    assert isinstance(answer, ChooseAnswer)  # noqa: S101 - what its template takes
    item = (await session.execute(select(Item).where(Item.id == card.item_id))).scalar_one()
    chat_id = uuid7()
    session.add(Chat(id=chat_id, user_id=await require_user(session), title=item.title[:_TITLE_LENGTH]))
    await session.flush()
    await touch(session, chat_id, tainted=item.tainted)
    await link_items(session, chat_id, [item.id])
    title = marked(item.title, new_mark()) if item.tainted else item.title
    text = f'What is in the way of "{title}"? {ANSWERS[answer.option]}. {await _history(session, item.id)}'
    await add_message(session, chat_id, text, own_words="")
    return OpenedChat(chat_id=chat_id, run_id=await open_turn(session, await lock_chat(session, chat_id)))


async def _history(session: AsyncSession, item_id: UUID) -> str:
    row, zone = PassedTime, await home_zone(session)
    query = select(row.starts_at, row.event_there).where(row.item_id == item_id).order_by(row.starts_at.desc())
    last = (await session.execute(query.limit(_MOST_TIMES))).all()[::-1]
    said = [
        f"{at.astimezone(zone):%a %d/%m %H:%M}{' (something in the calendar was there)' if there else ''}"
        for at, there in last
    ]
    return f"It was planned {', '.join(said)}, and isn't done."
