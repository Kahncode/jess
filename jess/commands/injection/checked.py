"""
What was checked, by the hash of each text (tech §4.4): once, whoever reads it.

A text with no row waits to be checked. One with a card is held back until you answer "Read it anyway".
"""

import hashlib
import uuid
from collections.abc import Collection, Iterable
from enum import IntEnum
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.decision_models import Decision
from jess.db.injection_models import CheckedText
from jess.db.user import require_user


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
    known = await verdicts_of(session, digests.values())
    return {text: known.get(digest, Verdict.UNCHECKED) for text, digest in digests.items()}


async def verdicts_of(session: AsyncSession, digests: Iterable[str]) -> dict[str, Verdict]:
    """By hash, of those that were checked."""
    query = (
        select(CheckedText.digest, CheckedText.decision_id, Decision.about)
        .outerjoin(Decision, Decision.id == CheckedText.decision_id)
        .where(CheckedText.digest.in_(set(digests)))
    )
    return {
        digest: Verdict.CLEAR if card is None or _may_be_read(about or {}, digest) else Verdict.HELD
        for digest, card, about in (await session.execute(query)).all()
    }


async def once_held(session: AsyncSession, texts: Iterable[str]) -> set[str]:
    """Of these, those that seemed to give orders when they were checked, whatever you answered since."""
    digests = {text: digest_of(text) for text in texts}
    query = select(CheckedText.digest).where(
        CheckedText.digest.in_(set(digests.values())), CheckedText.decision_id.is_not(None)
    )
    held = set((await session.execute(query)).scalars())
    return {text for text, digest in digests.items() if digest in held}


def _may_be_read(about: dict[str, Any], digest: str) -> bool:
    """You said so: of the card's one text, or of this one among those of a card about several."""
    of_several = any(each["digest"] == digest and each["read"] is True for each in about.get("found", ()))
    return about.get("read") is True or of_several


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
