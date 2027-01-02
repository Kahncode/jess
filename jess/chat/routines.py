"""
A part of your own in a routine you answer (features §10): a chat, opened when you come to it, and gone on with later.

It opens with the part's name, as if you had said it, so a turn answers. Those aren't words you wrote now: no fact is
"you said" by them (`own_words` is empty), and nothing is allowed by them (`jess.commands.effects.deciding`). Your words for the part are in the stable
part of the prompt.
"""

from uuid import UUID, uuid7

from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.agents.prompts import prompt
from jess.chat.store import add_message, lock_chat, open_turn, turn_at_work
from jess.commands.layer import CommandError
from jess.commands.routines.leaving_out import off_words
from jess.commands.routines.read import RoutineRunNotFoundError
from jess.commands.routines.told import told_before, what_to_do
from jess.commands.runs.leases import HeldRun
from jess.commands.series import clock
from jess.db.chat_models import Chat
from jess.db.routine_models import RoutineRunPart
from jess.db.user import require_user
from jess.outside.gate import Gate


class NotAChatError(CommandError):
    code = "not_a_chat"

    def __init__(self) -> None:
        super().__init__("This part isn't one you do in a chat")


class PartChat(BaseModel):
    chat_id: UUID
    # The turn at work, or the first, whose words come by `GET /api/runs/{id}/events`. None: it is your turn
    run_id: UUID | None


async def open_part(session: AsyncSession, run_id: UUID, shown_id: UUID) -> PartChat:
    """The part's chat, where you left it; a new one the first time, or once you deleted it."""
    query = select(RoutineRunPart).where(RoutineRunPart.id == shown_id, RoutineRunPart.run_id == run_id)
    shown = (
        await session.execute(query.with_for_update().execution_options(populate_existing=True))
    ).scalar_one_or_none()
    if shown is None:
        raise RoutineRunNotFoundError
    if shown.chat_id is not None:
        return PartChat(chat_id=shown.chat_id, run_id=await turn_at_work(session, shown.chat_id))
    if shown.state != "yours" or shown.part_run_id is not None:
        raise NotAChatError
    chat_id = uuid7()
    session.add(Chat(id=chat_id, user_id=await require_user(session), title=shown.name))
    await session.flush()
    await session.execute(update(RoutineRunPart).where(RoutineRunPart.id == shown.id).values(chat_id=chat_id))
    await add_message(session, chat_id, shown.name, own_words="")
    return PartChat(chat_id=chat_id, run_id=await open_turn(session, await lock_chat(session, chat_id)))


async def routine_part(session: AsyncSession, chat_id: UUID, assistant: str) -> str | None:
    """What the chat's model is told when the chat is a part of a routine. None: it isn't."""
    query = select(RoutineRunPart).where(RoutineRunPart.chat_id == chat_id)
    if (shown := (await session.execute(query)).scalar_one_or_none()) is None:
        return None
    off = await off_words(session, clock.now())
    return f"{prompt('routine-chat', assistant)}{off}\n\n{await what_to_do(session, shown)}"


async def before_part(held: HeldRun, gate: Gate, chat_id: UUID) -> list[str]:
    """What the parts before it in its routine found, for the turn that reads it."""
    async with held.record.transaction() as session:
        query = select(RoutineRunPart).where(RoutineRunPart.chat_id == chat_id)
        shown = (await session.execute(query)).scalar_one_or_none()
    told = None if shown is None else await told_before(held, gate, shown)
    return [f"[what came before this part]\n{told}"] if told else []
