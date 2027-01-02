"""What records the review's time in the Jess calendar, and what you did with it there (`keeping_time`)."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Self
from uuid import UUID

from pydantic import AwareDatetime
from sqlalchemy import delete, insert, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.pauses import day_and_time
from jess.commands.reviews.kinds import ReviewKind, name_of
from jess.commands.runs.pausing import MoveNextRoutine
from jess.db.review_models import ReviewTime
from jess.db.user import require_user

_LENGTH = timedelta(minutes=30)
_EXAMPLE = datetime(2027, 1, 8, 15, tzinfo=UTC)


class KeepReviewTime(Command[UUID]):
    """The time kept for the next review, with its event. `was`: the one it replaces."""

    command = "reviews.keep_time"
    was: UUID | None = None
    kind: ReviewKind
    # What its routine says
    length_min: int
    for_at: AwareDatetime
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    calendar_id: str
    event_id: str

    async def apply(self, session: AsyncSession) -> Done[UUID]:
        values = self.model_dump(exclude={"was"})
        if self.was is not None:
            # A row of its own: an event put back where it was is recorded, and undone, like any other
            await session.execute(delete(ReviewTime).where(ReviewTime.id == self.was))
        ids = {"id": uuid.uuid7(), "user_id": await require_user(session)}
        await session.execute(insert(ReviewTime).values(**ids, **values))
        minutes = (self.ends_at - self.starts_at) // timedelta(minutes=1)
        when = await day_and_time(session, self.starts_at)
        return Done(f"Kept {minutes} minutes for the {name_of(self.kind)}, {when}", ids["id"])

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls(
            kind=ReviewKind.WEEKLY,
            length_min=30,
            for_at=_EXAMPLE,
            starts_at=_EXAMPLE,
            ends_at=_EXAMPLE + _LENGTH,
            calendar_id="jess@example.com",
            event_id=uuid.uuid7().hex,
        )


class FreeReviewTime(Command[None]):
    """There is no review to come, so no time is kept for it."""

    command = "reviews.free_time"
    time_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        gone = delete(ReviewTime).where(ReviewTime.id == self.time_id).returning(ReviewTime.kind)
        name = name_of(ReviewKind((await session.execute(gone)).scalar_one()))
        return Done(f"The {name}'s time is free again", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        kept = await execute(session, await KeepReviewTime.example(session), actor=Actor.JESS)
        return cls(time_id=kept.value)


class FollowReviewTime(Command[None]):
    """You moved the review's time in Google, and the review with it, or deleted it: no time is kept for that one."""

    command = "reviews.follow_time"
    time_id: UUID
    # None: you deleted it
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    # What to move. None: the review stays at its time
    routine: str | None = None

    async def apply(self, session: AsyncSession) -> Done[None]:
        this = update(ReviewTime).where(ReviewTime.id == self.time_id).returning(ReviewTime.kind)
        if self.starts_at is None:
            freed = await session.execute(this.values(calendar_id=None, event_id=None))
            name = name_of(ReviewKind(freed.scalar_one()))
            return Done(f"You deleted the {name}'s time in Google. The review still comes", None)
        followed = await session.execute(this.values(starts_at=self.starts_at, ends_at=self.ends_at))
        name = name_of(ReviewKind(followed.scalar_one()))
        if self.routine is not None:
            await MoveNextRoutine(name=self.routine, to=self.starts_at).apply(session)
        when = await day_and_time(session, self.starts_at)
        return Done(f"You moved the {name} to {when} in Google", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        kept = await execute(session, await KeepReviewTime.example(session), actor=Actor.JESS)
        return cls(time_id=kept.value, starts_at=_EXAMPLE + _LENGTH, ends_at=_EXAMPLE + 2 * _LENGTH)
