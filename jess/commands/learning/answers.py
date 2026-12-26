"""
Your answers to what was found in outside material (features §3): accepted, changed or refused, by source and kind.

Written in the change set of the answer itself, so that undoing it takes it off the count.
"""

from enum import StrEnum
from uuid import UUID, uuid7

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.capture_models import CaptureThing
from jess.db.learning_models import ProposalAnswer
from jess.db.user import require_user

# How far back a row of yeses is looked for
_LOOKED_AT = 500


class Answer(StrEnum):
    """Stored: never rename one."""

    ACCEPTED = "accepted"
    CHANGED = "changed"
    REFUSED = "refused"


async def note_answer(  # noqa: PLR0913 - what is counted
    session: AsyncSession, thing_id: UUID, answer: Answer, *, space_id: UUID, source: str, kind: str
) -> None:
    """One row for each thing, as it was first proposed: a yes never makes up for a change or a no."""
    values = {"id": uuid7(), "user_id": await require_user(session), "thing_id": thing_id, "answer": answer}
    new = insert(ProposalAnswer).values(**values, space_id=space_id, source=source, kind=kind)
    if answer is Answer.ACCEPTED:
        await session.execute(new.on_conflict_do_nothing(index_elements=["thing_id"]))
        return
    await session.execute(new.on_conflict_do_update(index_elements=["thing_id"], set_={"answer": answer}))


async def yeses_in_a_row(session: AsyncSession, space_id: UUID, source: str, kind: str) -> int:
    """How many things you added had only yeses for this kind, since the last change or no. A long list counts once."""
    query = select(ProposalAnswer.answer, CaptureThing.capture_id)
    query = query.join(CaptureThing, CaptureThing.id == ProposalAnswer.thing_id).where(
        ProposalAnswer.space_id == space_id, ProposalAnswer.source == source, ProposalAnswer.kind == kind
    )
    captures: set[UUID] = set()
    for answer, capture_id in await session.execute(query.order_by(ProposalAnswer.id.desc()).limit(_LOOKED_AT)):
        if answer != Answer.ACCEPTED:
            return len(captures - {capture_id})
        captures.add(capture_id)
    return len(captures)
