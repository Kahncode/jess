"""
What can't answer for now (tech §4.3): a model at its limit or gone, or a whole place that is down or refuses its key.

It rests until the reset the place gave, and a little more; without one, for 5 minutes, then twice as long each time, up
to an hour. Kept in the database, so that every process knows.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.models.picks import Pick
from jess.db.model_models import ModelRest
from jess.db.user import require_user
from shared.models_contract import Place

# A place's clock isn't Jess's, and others wait for the same reset
_AFTER_RESET = timedelta(seconds=90)
_FIRST, _LONGEST = timedelta(minutes=5), timedelta(hours=1)
# No limit of a place is longer than a month: a reset further away is a mistake
_FURTHEST = timedelta(days=32)


@dataclass(frozen=True)
class Rest:
    until: datetime
    why: str


@dataclass(frozen=True)
class Rests:
    """All that rests, or did and hasn't answered since."""

    at: datetime
    rows: Sequence[ModelRest]

    def of(self, pick: Pick) -> Rest | None:
        """Until when the model can't be called, if it can't: the last of its own rest and its place's."""
        resting = [row for row in self._about(pick) if row.until > self.at]
        last = max(resting, key=lambda row: row.until, default=None)
        return None if last is None else Rest(last.until, last.why)

    def marks(self, pick: Pick) -> bool:
        """Whether it failed the last time: its answer is to be noted."""
        return bool(self._about(pick))

    def _about(self, pick: Pick) -> list[ModelRest]:
        return [row for row in self.rows if row.place == pick.place and row.model in {None, pick.model}]


async def read_rests(session: AsyncSession) -> Rests:
    query = select(ModelRest).execution_options(populate_existing=True)
    return Rests(await database_now(session), (await session.execute(query)).scalars().all())


def _how_long(failures: int) -> timedelta:
    # The power is bounded: a long one overflows
    return min(_FIRST * 2 ** min(failures - 1, 10), _LONGEST)


async def rest(session: AsyncSession, pick: Pick, why: str, reset: datetime | None, *, whole_place: bool) -> None:
    """It can't answer now. Calls that fail together count once: only a failure after a rest makes the next longer."""
    now, model = await database_now(session), None if whole_place else pick.model
    given = None if reset is None else min(max(reset, now) + _AFTER_RESET, now + _FURTHEST)
    values = {"place": pick.place.value, "model": model, "why": why, "failures": 1}
    first = insert(ModelRest).values(
        id=uuid.uuid7(), user_id=await require_user(session), **values, until=given or now + _how_long(1)
    )
    if (await session.execute(first.on_conflict_do_nothing().returning(ModelRest.id))).first() is not None:
        return
    same = (ModelRest.place == pick.place.value) & ModelRest.model.is_not_distinct_from(model)
    row = (await session.execute(select(ModelRest).where(same).with_for_update())).scalar_one_or_none()
    if row is None:
        return  # it just answered another call
    failures = row.failures if row.until > now else row.failures + 1
    until = given or (row.until if row.until > now else now + _how_long(failures))
    changed = {"why": why, "failures": failures, "until": max(until, row.until)}
    await session.execute(update(ModelRest).where(ModelRest.id == row.id).values(**changed))


async def answered(session: AsyncSession, pick: Pick) -> None:
    """It works again, and so does its place."""
    its = or_(ModelRest.model == pick.model, ModelRest.model.is_(None))
    await session.execute(delete(ModelRest).where(ModelRest.place == pick.place.value, its))


async def wake_place(session: AsyncSession, place: Place) -> None:
    """Its key was just tested: whatever it refused before is asked again."""
    await session.execute(delete(ModelRest).where(ModelRest.place == place.value))
