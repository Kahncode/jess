"""
Your picks as they are kept (tech §4.3, D212): for each, the models in the order they are tried.

A pick is the main model, the cheap one, or a role's own. `jess.commands.models.choosing` has the commands that change
them, and `roles` which one a role uses.
"""

import uuid
from collections.abc import Sequence
from typing import Annotated

from pydantic import BaseModel, StringConstraints
from sqlalchemy import ColumnElement, delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.model_models import MODEL_LENGTH, ModelChoice
from jess.db.user import require_user
from shared.models_contract import Place


class Pick(BaseModel, frozen=True):
    """A model, by the place it comes from and the name it has there."""

    place: Place
    model: Annotated[str, StringConstraints(min_length=1, max_length=MODEL_LENGTH)]


def pick_or_none(place: str | None, model: str | None) -> Pick | None:
    """As two columns keep one that may not be there."""
    return None if place is None or model is None else Pick(place=Place(place), model=model)


async def chosen_models(session: AsyncSession) -> dict[str, list[Pick]]:
    """The models of each pick, the first tried first. A pick without one isn't there."""
    query = select(ModelChoice.slot, ModelChoice.place, ModelChoice.model)
    chosen: dict[str, list[Pick]] = {}
    for slot, place, model in (await session.execute(query.order_by(ModelChoice.slot, ModelChoice.position))).all():
        chosen.setdefault(slot, []).append(Pick(place=Place(place), model=model))
    return chosen


def _is(slot: str, pick: Pick) -> tuple[ColumnElement[bool], ...]:
    return ModelChoice.slot == slot, ModelChoice.place == pick.place.value, ModelChoice.model == pick.model


async def put(session: AsyncSession, slot: str, pick: Pick, instead_of: Pick | None, voice: str | None = None) -> None:
    """In the place of another of the list, or at its end. One that was there already moves."""
    at = None
    if instead_of is not None:
        found = await session.execute(select(ModelChoice.position).where(*_is(slot, instead_of)))
        at = found.scalar_one_or_none()
    if at is None:
        last = select(func.coalesce(func.max(ModelChoice.position), -1)).where(ModelChoice.slot == slot)
        at = (await session.execute(last)).scalar_one() + 1
    if instead_of is not None and instead_of != pick:
        await remove(session, slot, pick)
    there = instead_of or pick
    changed = (
        update(ModelChoice)
        .where(*_is(slot, there))
        .values(place=pick.place.value, model=pick.model, position=at, voice=voice)
        .returning(ModelChoice.id)
    )
    if (await session.execute(changed)).first() is None:
        values = {"id": uuid.uuid7(), "user_id": await require_user(session), "slot": slot, "position": at}
        values |= {"place": pick.place.value, "model": pick.model, "voice": voice}
        await session.execute(insert(ModelChoice).values(**values))


async def remove(session: AsyncSession, slot: str, pick: Pick) -> bool:
    removed = delete(ModelChoice).where(*_is(slot, pick)).returning(ModelChoice.id)
    return (await session.execute(removed)).first() is not None


async def clear(session: AsyncSession, slot: str) -> None:
    await session.execute(delete(ModelChoice).where(ModelChoice.slot == slot))


async def order(session: AsyncSession, slot: str, picks: Sequence[Pick]) -> None:
    """These are all those of the list."""
    for position, pick in enumerate(picks):
        await session.execute(update(ModelChoice).where(*_is(slot, pick)).values(position=position))
