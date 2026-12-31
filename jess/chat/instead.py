"""
"No, because…" (features §9, D16): what you say with a no to an approval is a new instruction, not a final no.

It goes in the chat that asked, as if you had written it there, or in a new one when a routine or background work asked. Work a
chat handed over goes on with it itself (`work_waiting`).
Its turn revises what was asked, and shows a new card. "Change it" on a draft (`change_in`), or on a message you send
yourself (`change_message`), has the same card say the new text.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.chat.sending import NewChat, create_chat
from jess.chat.store import add_message, close_lost, lock_chat, open_turn, touch, turn_at_work
from jess.commands.decisions.templates import ANSWER, PAYLOAD, ApproveAnswer
from jess.commands.effects.approving import asked_of
from jess.commands.effects.cards import KIND
from jess.commands.effects.emails import EmailTold
from jess.commands.keys import KeyInAnswerError
from jess.commands.mail.drafts import DraftNotFoundError
from jess.commands.mail_replies.hand_off import handed_over
from jess.commands.mail_replies.kept import draft_row
from jess.commands.repairs.cards import to_try
from jess.commands.repairs.rules import queue_again
from jess.commands.repeats.offer import to_write
from jess.commands.routines.chaining import try_again
from jess.db.chat_models import Chat
from jess.db.decision_models import Decision
from jess.outside.markers import marked, new_mark
from jess.parsing.keys import find_keys

_TITLE_LENGTH = 200


async def instruction_in(session: AsyncSession, card: Decision) -> UUID | None:
    """The turn that answers it, to start once this is committed. None: the card says nothing, or a turn at work reads it."""
    answer = ANSWER.validate_python(card.answer) if card.kind == KIND.name and card.answer else None
    if not isinstance(answer, ApproveAnswer) or answer.reason is None:
        return None
    asked, title = await asked_of(session, card.id), PAYLOAD.validate_python(card.payload).title
    return await _say(session, asked.chat_id, title, 'No to "{}".', answer.reason, tainted=asked.tainted)


async def goes_on_in(session: AsyncSession, card: Decision) -> UUID | None:
    """
    The turn your answer to a card starts, as above.

    It writes the script or the skill you said yes to, or tries again what broke in a chat. A planning rule is mended
    again by itself, and a part of a routine runs again.
    """
    if (yes := to_write(card)) is not None:
        chat_id, kept = yes
        words = f"Yes, make it {kept}: write it now, then say in one sentence what it does each time."
        return await _say(session, chat_id, PAYLOAD.validate_python(card.payload).title, "{}", words, tainted=False)
    if (what := to_try(card)) is None:
        return None
    of, name, repair_id = what
    if of == "rule":
        await queue_again(session, repair_id)
        return None
    if of == "routine":
        await try_again(session, UUID(name))
        return None
    title = PAYLOAD.validate_python(card.payload).title
    return await _say(session, UUID(name), title, 'About "{}":', "Try again.", tainted=True)


async def change_in(session: AsyncSession, draft_id: UUID, change: str) -> tuple[UUID, UUID | None]:
    """What you want changed in a draft, in the chat that wrote it. The chat, and the turn to start, as above."""
    row = await draft_row(session, draft_id)
    if row is None or row.state != "open" or row.shown is None:
        raise DraftNotFoundError
    if find_keys(change):
        raise KeyInAnswerError
    title = EmailTold.model_validate(row.shown).subject or "No subject"
    chat_id = await _chat(session, row.chat_id, title, tainted=True)
    told = f'Change the draft "{{}}" (draft_id {row.id}).'
    return chat_id, await _say(session, chat_id, title, told, change, tainted=True)


async def change_message(session: AsyncSession, decision_id: UUID, change: str) -> tuple[UUID, UUID | None]:
    """The same for a message Jess can't send, by its card."""
    card, kept = await handed_over(session, decision_id)
    if find_keys(change):
        raise KeyInAnswerError
    title = PAYLOAD.validate_python(card.payload).title
    chat_id = await _chat(session, kept.chat_id, title, tainted=True)
    told = f'Change the message "{{}}" (decision_id {card.id}).'
    return chat_id, await _say(session, chat_id, title, told, change, tainted=True)


async def _chat(session: AsyncSession, chat_id: UUID | None, title: str, *, tainted: bool) -> UUID:
    """The one that asked, or a new one."""
    chat_id = chat_id if chat_id and await session.get(Chat, chat_id) else None
    if chat_id is None:
        chat_id = (await create_chat(session, NewChat())).chat_id
        # The card may quote words of someone else
        await touch(session, chat_id, title=title[:_TITLE_LENGTH], tainted=tainted)
    return chat_id


async def _say(  # noqa: PLR0913 - what is said, and where
    session: AsyncSession, chat_id: UUID | None, title: str, about: str, words: str, *, tainted: bool
) -> UUID | None:
    """`about`: code's own words around the title."""
    chat_id = await _chat(session, chat_id, title, tainted=tainted)
    chat = await lock_chat(session, chat_id)
    await close_lost(session, chat_id)
    # The card's words may be someone else's, and what you say isn't: they stay marked in it
    shown = marked(title, new_mark()) if tainted or chat.tainted else title
    await add_message(session, chat_id, f"{about.replace('{}', shown)} {words}", words)
    await touch(session, chat_id)
    return None if await turn_at_work(session, chat.id) else await open_turn(session, chat)
