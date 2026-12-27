"""
"No, because…" (features §9, D16): what you say with a no to an approval is a new instruction, not a final no.

It goes in the chat that asked, as if you had written it there, or in a new one when a routine or background work asked.
Its turn revises what was asked, and shows a new card.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.chat.sending import NewChat, create_chat
from jess.chat.store import add_message, close_lost, lock_chat, open_turn, touch, turn_at_work
from jess.commands.decisions.templates import ANSWER, PAYLOAD, ApproveAnswer
from jess.commands.effects.approving import asked_of
from jess.commands.effects.cards import KIND
from jess.db.chat_models import Chat
from jess.db.decision_models import Decision
from jess.outside.markers import marked, new_mark

_TITLE_LENGTH = 200


async def instruction_in(session: AsyncSession, card: Decision) -> UUID | None:
    """The turn that answers it, to start once this is committed. None: the card says nothing, or a turn at work reads it."""
    answer = ANSWER.validate_python(card.answer) if card.kind == KIND.name and card.answer else None
    if not isinstance(answer, ApproveAnswer) or answer.reason is None:
        return None
    asked, title = await asked_of(session, card.id), PAYLOAD.validate_python(card.payload).title
    chat_id = asked.chat_id if asked.chat_id and await session.get(Chat, asked.chat_id) else None
    if chat_id is None:
        chat_id = (await create_chat(session, NewChat())).chat_id
        # The card may quote words of someone else
        await touch(session, chat_id, title=title[:_TITLE_LENGTH], tainted=asked.tainted)
    chat = await lock_chat(session, chat_id)
    await close_lost(session, chat_id)
    # The card's words may be someone else's, and what you say isn't: they stay marked in it
    shown = marked(title, new_mark()) if asked.tainted or chat.tainted else title
    await add_message(session, chat_id, f'No to "{shown}". {answer.reason}', answer.reason)
    await touch(session, chat_id)
    return None if await turn_at_work(session, chat.id) else await open_turn(session, chat)
