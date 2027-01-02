"""The part of a review you stopped at, the same on any device."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import NotFoundError
from jess.commands.reviews.kinds import ReviewKind
from jess.commands.reviews.rows import get_open
from jess.db.review_models import Review
from jess.db.routine_models import RoutineRun, RoutineRunPart


class PartNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("The review has no such part")


class StoppedAt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    part_id: UUID


async def at_part(session: AsyncSession, review: Review) -> UUID | None:
    at = select(RoutineRun.at_part_id).where(RoutineRun.run_id == review.run_id)
    return (await session.execute(at)).scalar_one()


async def stop_at(session: AsyncSession, kind: ReviewKind, review_id: UUID, part_id: UUID) -> None:
    """Where you are in it, for any device. Kept with its run, which is history: no change of yours, and no undo."""
    review = await get_open(session, review_id, kind)
    of_run = select(RoutineRunPart.id).where(RoutineRunPart.id == part_id, RoutineRunPart.run_id == review.run_id)
    if (await session.execute(of_run)).scalar_one_or_none() is None:
        raise PartNotFoundError
    await session.execute(update(RoutineRun).where(RoutineRun.run_id == review.run_id).values(at_part_id=part_id))
