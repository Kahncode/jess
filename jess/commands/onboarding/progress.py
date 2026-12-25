"""
The onboarding's progress: what you did with each step, and when you first finished.

Whether a step is done is read from what it sets up (the app's `useStepsDone`), not stored. What is stored is what the
data can't tell: a step you skipped, which Settings, You lists until it is done; one you confirmed though what it sets
up was there already, such as your windows; that you finished once; and the steps and features you met, so a release that
adds one raises a card only for what you never saw.
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, Done, execute
from jess.db.onboarding_models import MARK_KEY, Onboarding, OnboardingMark
from jess.db.user import require_user

# A step's id ("you"), or a feature's ("feature:import")
StepKey = Annotated[str, StringConstraints(pattern=MARK_KEY)]


class MarkState(StrEnum):
    # It was there when you finished, or you opened it from its card
    MET = "met"
    SKIPPED = "skipped"
    # You confirmed what was there already, which no data tells
    CONFIRMED = "confirmed"


class OnboardingView(BaseModel):
    # When you first passed the last step; None until then
    finished_at: datetime | None
    # What you did with each step or feature, by its key; one with no mark you never met
    marks: dict[str, MarkState]


async def read_onboarding(session: AsyncSession) -> OnboardingView:
    finished = (await session.execute(select(Onboarding.finished_at))).scalar_one_or_none()
    marks = await session.execute(select(OnboardingMark.key, OnboardingMark.state).order_by(OnboardingMark.key))
    return OnboardingView(finished_at=finished, marks={key: MarkState(state) for key, state in marks.all()})


async def mark(session: AsyncSession, key: str, state: MarkState, *, replace: bool) -> None:
    """Mark a step or a feature; with `replace`, over the mark it has, else only when it has none."""
    statement = upsert(OnboardingMark).values(
        id=uuid.uuid7(), user_id=await require_user(session), key=key, state=state.value
    )
    if replace:
        statement = statement.on_conflict_do_update(
            index_elements=["user_id", "key"],
            set_={"state": state.value},
            where=OnboardingMark.state != state.value,
        )
    else:
        statement = statement.on_conflict_do_nothing(index_elements=["user_id", "key"])
    await session.execute(statement)


class SkipStep(Command[OnboardingView]):
    """Skip a step for now: Settings, You lists it with Set up until what it sets up is there."""

    command = "onboarding.skip"
    key: StepKey

    async def apply(self, session: AsyncSession) -> Done[OnboardingView]:
        await mark(session, self.key, MarkState.SKIPPED, replace=True)
        return Done("Skipped. It's in Settings when you want it.", await read_onboarding(session))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls(key="you")


class ConfirmStep(Command[OnboardingView]):
    """Pass a step that shows what Jess starts from, changed or not: it is done."""

    command = "onboarding.confirm"
    key: StepKey

    async def apply(self, session: AsyncSession) -> Done[OnboardingView]:
        await mark(session, self.key, MarkState.CONFIRMED, replace=True)
        return Done("Set up a step. You can change it in Settings.", await read_onboarding(session))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls(key="windows")


class MeetStep(Command[OnboardingView]):
    """You opened a step from its card: it is no longer new to you."""

    command = "onboarding.meet"
    key: StepKey

    async def apply(self, session: AsyncSession) -> Done[OnboardingView]:
        await mark(session, self.key, MarkState.MET, replace=False)
        return Done("Opening the first step", await read_onboarding(session))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls(key="feature:example")


class FinishOnboarding(Command[OnboardingView]):
    """
    You passed the last step: the first time, the onboarding is finished.

    Each time, every step and feature of this release you hadn't met is met, so none of them comes as a card later.
    """

    command = "onboarding.finish"
    # Every step and feature the app has
    keys: Annotated[list[StepKey], Field(max_length=200)]

    async def apply(self, session: AsyncSession) -> Done[OnboardingView]:
        statement = upsert(Onboarding).values(user_id=await require_user(session))
        await session.execute(statement.on_conflict_do_nothing(index_elements=["user_id"]))
        for key in self.keys:
            await mark(session, key, MarkState.MET, replace=False)
        return Done("Finished setting up", await read_onboarding(session))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await execute(session, SkipStep(key="help"), actor=Actor.YOU)
        return cls(keys=["sign-in", "you", "help"])
