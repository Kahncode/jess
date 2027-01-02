"""Which models answered in a run, and whether those before them in their list couldn't (tech §4.3)."""

from collections.abc import Collection
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.model_models import CostEntry
from shared.models_contract import Place


class AnsweredBy(BaseModel):
    place: Place
    model: str
    # What for, as `jess.commands.models.roles.Role` names it
    role: str
    # It wasn't the first of its list, at least once: those before it were at their limit, or down
    instead: bool


async def answered_by(session: AsyncSession, run_ids: Collection[UUID]) -> dict[UUID, list[AnsweredBy]]:
    """By run, in the order they first answered."""
    entry = CostEntry
    whose = entry.run_id, entry.role, entry.place, entry.model
    # A call that failed wrote nothing, and one that was cut has no figure of its place
    whole = entry.written_tokens > 0, ~entry.estimated
    query = select(*whose, func.bool_or(entry.instead)).where(entry.run_id.in_(run_ids), *whole)
    found: dict[UUID, list[AnsweredBy]] = {}
    for run_id, role, place, model, instead in await session.execute(
        query.group_by(*whose).order_by(func.min(entry.created_at), entry.role, entry.model)
    ):
        answered = AnsweredBy(place=Place(place), model=model, role=role, instead=instead)
        if run_id is not None:
            found.setdefault(run_id, []).append(answered)
    return found
