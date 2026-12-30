"""
What a run may write in the brain, and how sure Jess is of it (features §16, tech §4.1, D136).

The commands check it themselves, whatever the tool or the prompt says:

- Something you said names your words, which are looked for in the messages of the run's own chat. Once the run read
  someone else's, the fact is one of your sentences whole, word for word: a part of one may say the opposite.
- After reading someone else's words, a run adds claims at once. Correcting, forgetting and the core facts take your yes.
"""

import re
import unicodedata
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.known import Confidence, one_line
from jess.commands.brain.paths import CORE_FACTS
from jess.commands.layer import CommandError
from jess.db.chat_models import Message
from jess.db.fencing import fence_of
from jess.db.time_models import Run

# Where a sentence ends: at its mark, or with its line
_SENTENCE = re.compile(r"(?<=[.!?…])\s+|\n+")
_BULLET = re.compile(r"^(?:[-*+•]\s+)+")
_QUOTES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"'})


class NeedsYesError(CommandError):
    """The run read someone else's words: what it asks for is a card."""

    status = 403
    code = "needs_yes"

    def __init__(self) -> None:
        super().__init__("After reading someone else's words, this changes only with the user's yes")


class NotSaidError(CommandError):
    status = 403
    code = "not_said"

    def __init__(self) -> None:
        super().__init__("The user said nothing like this in this conversation")


class OnlyClaimsError(CommandError):
    status = 403
    code = "only_a_claim"

    def __init__(self) -> None:
        super().__init__("After reading someone else's words, a fact is a claim that names its source")


class FactsOnlyError(CommandError):
    status = 403
    code = "facts_only"

    def __init__(self) -> None:
        super().__init__("A page is started empty here: each fact then says how it is known")


@dataclass(frozen=True)
class RunAtWork:
    id: UUID
    tainted: bool
    # Its chat, a turn of it or work it handed over
    chat_id: UUID | None


@dataclass(frozen=True)
class Said:
    """Words of yours, found: the message, and the sentences that hold them, as you wrote them."""

    message_id: UUID
    sentences: str


async def run_at_work(session: AsyncSession) -> RunAtWork | None:
    """The run whose transaction it is. None: you, or code of Jess outside any run."""
    if (fence := fence_of(session)) is None:
        return None
    row = (
        await session.execute(
            select(Run.tainted, func.coalesce(Run.chat_id, Run.works_for_id).label("chat_id")).where(
                Run.id == fence.run_id
            )
        )
    ).one()
    return RunAtWork(fence.run_id, row.tainted, row.chat_id)


async def find_said(session: AsyncSession, run: RunAtWork, words: str) -> Said | None:
    """The latest message of yours in the run's chat that has these words. None: you didn't write them there."""
    if run.chat_id is None or not (wanted := plain(words)):
        return None
    query = (
        select(Message.id, Message.text, Message.own_words)
        .where(Message.chat_id == run.chat_id, Message.author == "you", Message.run_id.is_not(None))
        .order_by(Message.id.desc())
    )
    for message_id, text, own_words in (await session.execute(query)).all():
        if (found := _sentences_with(wanted, text if own_words is None else own_words)) is not None:
            return Said(message_id, found)
    return None


async def refuse_unless_yours_to_change(session: AsyncSession) -> None:
    """For what a run that read someone else's words may only propose."""
    if (run := await run_at_work(session)) is not None and run.tainted:
        raise NeedsYesError


async def check_fact(
    session: AsyncSession, path: str, text: str, confidence: Confidence, said: str | None
) -> tuple[RunAtWork, UUID | None] | None:
    """The run that writes this fact, and the message of yours it comes from. None outside a run, where you write."""
    if (run := await run_at_work(session)) is None:
        return None
    if run.tainted and path == CORE_FACTS:
        raise NeedsYesError
    if confidence is not Confidence.STATED:
        if run.tainted and confidence is not Confidence.CLAIMED:
            raise OnlyClaimsError
        return run, None
    found = None if said is None else await find_said(session, run, said)
    if found is None or (run.tainted and not _same_sentences(text, found.sentences)):
        raise NotSaidError
    return run, found.message_id


def plain(text: str) -> str:
    """Without what a model changes when it copies: case, the kind of quotes and spaces."""
    return one_line(unicodedata.normalize("NFKC", text).translate(_QUOTES)).casefold()


def _same_sentences(one: str, other: str) -> bool:
    return plain(one).rstrip(".! ") == plain(other).rstrip(".! ")


def _sentences_with(wanted: str, text: str) -> str | None:
    """The fewest whole sentences in a row of the text that hold the words."""
    sentences = [each for part in _SENTENCE.split(text) if (each := _BULLET.sub("", part.strip()))]
    holds = re.compile(rf"(?<!\w){re.escape(wanted)}(?!\w)")
    said = [plain(each) for each in sentences]
    if not holds.search(" ".join(said)):
        return None
    # The first end that holds them, then the last start that still does
    end = next(n for n in range(1, len(said) + 1) if holds.search(" ".join(said[:n])))
    start = next(n for n in range(end - 1, -1, -1) if holds.search(" ".join(said[n:end])))
    return " ".join(sentences[start:end])
