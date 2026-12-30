"""
What a chat's turn did for you, kept to know it again: your own words, by the start of each, and the tools it took.

A question answered from what is there, or in one step, isn't a task worth keeping, nor one a script or a skill did.
"""

import re
import unicodedata
from uuid import UUID, uuid7

from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.repeats.same_task import queue_look
from jess.commands.runs.leases import HeldRun
from jess.db.chat_models import Message
from jess.db.learned_models import AskedTask
from jess.db.run_models import ToolCall
from jess.db.user import require_user

# Those that already do it by what is kept, or keep it now
_KEPT = frozenset({"scripts_run", "scripts_write", "skills_read", "skills_write"})
_CODE = "code_run"
_FEWEST_STEPS = 2
_SAID_LENGTH = 4_000
# "invoices" and "invoice", "additionner" and "additionne": the start says enough
_STEM, _SHORTEST = 6, 3
_MOST_WORDS = 60
_SHARED, _ALIKE = 2, 0.5
_COMPARED = 200


async def note_asked(session: AsyncSession, held: HeldRun) -> None:
    """In the transaction that keeps the reply. A model is asked only when something before looks like it."""
    if held.chat_id is None or not {"scripts_write", "work_hand_over"} <= held.grants:
        # Only a chat of your own
        return
    steps = await _steps(session, held.id)
    said = await _said(session, held.id)
    words = stems(said)
    if not steps or len(words) < _SHARED:
        return
    new = uuid7()
    before = await _nearest(session, words, steps)
    # You answered for it already, or nothing in it was worth keeping: it stays so
    settled = before is not None and before.settled
    values = {"id": new, "user_id": await require_user(session), "run_id": held.id, "chat_id": held.chat_id}
    values |= {"said": said, "words": sorted(words)[:_MOST_WORDS], "steps": sorted(steps), "settled": settled}
    task_id = before.task_id if before is not None and settled else new
    await session.execute(insert(AskedTask).values(task_id=task_id, **values))
    if before is not None and not settled:
        await queue_look(session, before.id, new)


async def _steps(session: AsyncSession, run_id: UUID) -> set[str]:
    """Empty: too little, or a script or a skill did it."""
    query = select(ToolCall.tool).where(ToolCall.run_id == run_id, ToolCall.status == "done")
    made = list((await session.execute(query)).scalars())
    if (len(made) < _FEWEST_STEPS and _CODE not in made) or _KEPT & set(made):
        return set()
    return set(made)


async def _said(session: AsyncSession, run_id: UUID) -> str:
    query = (
        select(func.coalesce(Message.own_words, Message.text))
        .where(Message.run_id == run_id, Message.author == "you")
        .order_by(Message.id)
    )
    return "\n".join((await session.execute(query)).scalars()).strip()[:_SAID_LENGTH]


def stems(said: str) -> set[str]:
    """The start of each word, without case or accents. Numbers change from one time to the next."""
    plain = "".join(
        each for each in unicodedata.normalize("NFKD", said.casefold()) if unicodedata.category(each) != "Mn"
    )
    return {word[:_STEM] for word in re.findall(r"[^\W\d_]+", plain) if len(word) >= _SHORTEST}


async def _nearest(session: AsyncSession, words: set[str], steps: set[str]) -> AskedTask | None:
    """The one before that shares half of the words of the shorter of the two, and a step."""
    row = AskedTask
    alike = select(row).where(row.words.overlap(sorted(words)), row.steps.overlap(sorted(steps)))
    found: tuple[float, AskedTask] | None = None
    for each in (await session.execute(alike.order_by(row.id.desc()).limit(_COMPARED))).scalars():
        shared = len(words & set(each.words))
        score = shared / min(len(words), len(each.words))
        if shared >= _SHARED and score >= _ALIKE and (found is None or score > found[0]):
            found = score, each
    return found[1] if found else None
