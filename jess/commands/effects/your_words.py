"""What you wrote for what a run does: the messages it answers, without the words of others that Jess put in them."""

import re
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.chat_models import Message
from jess.db.models import Decision

_NO = 'No to "'


def no_because(title: str, reason: str) -> str:
    """Your no with a reason, as the chat has it. The card's title may quote someone else: only the reason is yours."""
    return f'{_NO}{title}". {reason}'


async def your_words(session: AsyncSession, run_id: UUID | None) -> list[str]:
    """The oldest first. Empty for a run that answers no message."""
    if run_id is None:
        return []
    written = select(Message.text).where(Message.run_id == run_id, Message.author == "you").order_by(Message.id)
    texts = list((await session.execute(written)).scalars())
    if not any(text.startswith(_NO) for text in texts):
        return texts
    title, reason = Decision.payload["title"].astext, Decision.answer["reason"].astext
    noes = (await session.execute(select(title, reason).where(reason.is_not(None)))).all()
    reasons = {no_because(*each): each[1] for each in noes}
    return [reasons.get(text, text) for text in texts]


def names(text: str, title: str) -> bool:
    """Whether the text has the whole title in it, however it is cased and punctuated."""
    whole = _words(title)
    return bool(whole) and f" {whole} " in f" {_words(text)} "


def _words(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))
