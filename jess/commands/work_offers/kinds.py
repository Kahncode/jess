"""
The kinds of work Jess learned, one space at a time (features §9, tech §2.6; D195).

A model tells which kind some work is, or names a new one. All else is code's: whether you allow it, read from your
trust rules alone, how many yeses in a row it had, and how long it isn't offered after a no.
"""

from datetime import datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid7

from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.effects.actions import OWN
from jess.commands.effects.work_actions import work_action
from jess.commands.series import clock
from jess.db.effect_models import TrustRuleRow
from jess.db.user import require_user
from jess.db.work_offer_models import WorkKind, WorkOffer
from shared.effect_contract import Level

# After a no or a correction, twice as long after each one more in a row
_QUIET, _LONGEST = timedelta(days=3), timedelta(days=96)
# Those a model is told of: the last ones used
_MOST_TOLD = 40

# A few plain words: no sentence, mark or link fits in it
KindName = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=60, pattern=r"^[^\W_][\w ,'&/+-]*$", min_length=1)
]


class NamedKind(BaseModel):
    """A new kind, in Jess's words."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    # After "Don't ask again to": "compare offers"
    name: KindName
    # What belongs to it, in a sentence
    belongs: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


async def level_of(session: AsyncSession, kind: WorkKind) -> Level | None:
    """What you decided for it. None: nothing, so it asks."""
    query = select(TrustRuleRow.level).where(
        TrustRuleRow.connection == OWN,
        TrustRuleRow.action == work_action(kind.id),
        TrustRuleRow.space_id == kind.space_id,
        TrustRuleRow.recipient.is_(None),
    )
    level = (await session.execute(query)).scalar_one_or_none()
    return None if level is None else Level(level)


async def is_allowed(session: AsyncSession, kind: WorkKind) -> bool:
    return await level_of(session, kind) is Level.TELL


async def told_kinds(session: AsyncSession, space_id: UUID) -> list[WorkKind]:
    """For a model to choose among. One named beside someone else's words isn't, until you said yes to it."""
    last = select(WorkOffer.id).where(WorkOffer.kind_id == WorkKind.id).order_by(WorkOffer.id.desc()).limit(1)
    used = last.correlate(WorkKind).scalar_subquery()
    query = select(WorkKind).where(WorkKind.space_id == space_id, ~WorkKind.outside)
    return list((await session.scalars(query.order_by(used.desc().nulls_last(), WorkKind.id).limit(_MOST_TOLD))).all())


async def keep_kind(session: AsyncSession, space_id: UUID, named: NamedKind, *, outside: bool) -> WorkKind:
    """The kind of that name in the space, or a new one. `outside`: it was named beside someone else's words."""
    query = select(WorkKind).where(WorkKind.space_id == space_id, func.lower(WorkKind.name) == named.name.lower())
    there = await session.scalar(query.execution_options(populate_existing=True))
    if there is None:
        values = {"id": uuid7(), "user_id": await require_user(session), "space_id": space_id, "outside": outside}
        # Its card shows its name alone, so nothing else that came beside such words is kept
        belongs = None if outside else named.belongs
        await session.execute(insert(WorkKind).values(**values, name=named.name, belongs=belongs))
        return (await session.scalars(query)).one()
    if there.outside and not outside:
        values = {"outside": False, "belongs": named.belongs}
        await session.execute(update(WorkKind).where(WorkKind.id == there.id).values(**values))
        await session.refresh(there)
    return there


async def seen_by_you(session: AsyncSession, kind_id: UUID) -> None:
    """You said yes to work of it, with its name on the card: from now on it is a kind like the others."""
    seen = update(WorkKind).where(WorkKind.id == kind_id, WorkKind.outside)
    await session.execute(seen.values(outside=False))


async def _answers(session: AsyncSession, kind_id: UUID) -> list[tuple[datetime, bool]]:
    """When you said yes to work of this kind, or no, or that it wasn't right, the last first."""
    query = select(WorkOffer.state, WorkOffer.answered_at, WorkOffer.corrected_at).where(WorkOffer.kind_id == kind_id)
    found: list[tuple[datetime, bool]] = []
    for state, answered_at, corrected_at in (await session.execute(query)).all():
        if corrected_at is not None:
            found.append((corrected_at, False))
        elif answered_at is not None:
            found.append((answered_at, state == "accepted"))
    return sorted(found, reverse=True)


async def yeses_in_a_row(session: AsyncSession, kind_id: UUID) -> int:
    """Since the last no or correction, which starts the count again."""
    answers = await _answers(session, kind_id)
    return next((at for at, (_, yes) in enumerate(answers) if not yes), len(answers))


async def is_quiet(session: AsyncSession, kind_id: UUID) -> bool:
    """Whether it isn't offered now: for three days after a no or a correction, and twice as long after each one more."""
    answers = await _answers(session, kind_id)
    noes = next((at for at, (_, yes) in enumerate(answers) if yes), len(answers))
    if not noes:
        return False
    return clock.now() < answers[0][0] + min(_QUIET * 2 ** min(noes - 1, 10), _LONGEST)
