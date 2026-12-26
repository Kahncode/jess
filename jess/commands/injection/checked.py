"""
What was checked, by the hash of each text (tech §4.4): once, whoever reads it.

A text with no row waits to be checked. One with a card is held back until you answer "Read it anyway".
"""

import hashlib
import uuid
from collections.abc import Collection, Iterable
from enum import IntEnum
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.decision_models import Decision
from jess.db.injection_models import CheckedText
from jess.db.user import require_user

READ = "read"


class Verdict(IntEnum):
    """Whether models may read a text. The worst of a thing's texts holds for all of them."""

    CLEAR = 0
    # Not checked yet: the check failed, or none ran
    UNCHECKED = 1
    # It seemed to give orders, and you didn't say to read it
    HELD = 2


def digest_of(text: str) -> str:
    return hashlib.sha256(text.strip().encode("utf-8", "replace")).hexdigest()


async def verdicts(session: AsyncSession, texts: Iterable[str]) -> dict[str, Verdict]:
    digests = {text: digest_of(text) for text in texts}
    query = (
        select(CheckedText.digest, CheckedText.decision_id, Decision.answer)
        .outerjoin(Decision, Decision.id == CheckedText.decision_id)
        .where(CheckedText.digest.in_(set(digests.values())))
    )
    known = {
        digest: Verdict.CLEAR if card is None or (answer or {}).get("option") == READ else Verdict.HELD
        for digest, card, answer in (await session.execute(query)).all()
    }
    return {text: known.get(digest, Verdict.UNCHECKED) for text, digest in digests.items()}


async def note_checked(session: AsyncSession, texts: Collection[str], decision_id: UUID | None = None) -> None:
    """`decision_id`: the card of those that seem to give orders. The first verdict on a text stays."""
    shared = {"user_id": await require_user(session), "decision_id": decision_id}
    rows = [{"id": uuid.uuid7(), **shared, "digest": digest} for digest in sorted({digest_of(each) for each in texts})]
    if rows:
        await session.execute(insert(CheckedText).on_conflict_do_nothing(), rows)


async def warned_of(session: AsyncSession, decision_id: UUID) -> set[str]:
    """The hashes of the texts a card is about."""
    query = select(CheckedText.digest).where(CheckedText.decision_id == decision_id)
    return set((await session.execute(query)).scalars())
