"""
`/api/onboarding`: the wizard's progress, and the spaces and labels of "What to help with" (features §4b).

Skipping a step, finishing, and the cards of what a release adds after you finished.
"""

from http import HTTPStatus
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.onboarding.helping import ChooseHelp
from jess.commands.onboarding.news import News, RaiseNews
from jess.commands.onboarding.progress import (
    ConfirmStep,
    FinishOnboarding,
    OnboardingView,
    SkipStep,
    StepKey,
    read_onboarding,
)
from jess.commands.rituals.shipping import turn_on_shipped
from jess.commands.series import clock

router = APIRouter(prefix="/onboarding", tags=["onboarding"])


class Step(BaseModel):
    key: StepKey


class Keys(BaseModel):
    keys: Annotated[list[StepKey], Field(max_length=200)]


class Release(BaseModel):
    # This release's steps not done yet, and its features worth trying, with their cards' words
    news: Annotated[list[News], Field(max_length=200)]


@router.get("")
async def get_onboarding(session: Session) -> OnboardingView:
    return await read_onboarding(session)


@router.post("/skip")
async def skip_step(session: Session, body: Step) -> Written[OnboardingView]:
    """Skip a step for now: Settings, You lists it until it is done."""
    return Written.of(await execute(session, SkipStep(key=body.key), actor=Actor.YOU))


class Confirmed(Step):
    # Of the routines' step: those Jess ships that you turned off on the card, by their ids
    without: Annotated[list[UUID], Field(max_length=200)] | None = None


# The step that shows the routines Jess ships
_ROUTINES = "routines"


@router.post("/confirm")
async def confirm_step(session: Session, body: Confirmed) -> Written[OnboardingView]:
    """
    Pass a step whose data was there already, such as your windows: it is done.

    That of the routines turns on those Jess ships that never ran, but for `without`: each by its first run.
    """
    if body.key == _ROUTINES:
        await turn_on_shipped(session, body.without or (), clock.now())
    return Written.of(await execute(session, ConfirmStep(key=body.key), actor=Actor.YOU))


@router.post("/finish")
async def finish(session: Session, body: Keys) -> Written[OnboardingView]:
    """The last step passed, with every step and feature the app has: none of them comes as a card later."""
    return Written.of(await execute(session, FinishOnboarding(keys=body.keys), actor=Actor.YOU))


@router.post("/news")
async def raise_news(session: Session, body: Release) -> Written[int]:
    """Once you finished, one card for each step and feature you never met, raised once: how many were raised."""
    return Written.of(await execute(session, RaiseNews(news=body.news), actor=Actor.JESS))


_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.CONFLICT: {"description": "Refused: `space_not_empty`, `space_name_taken`, `label_name_taken`"},
}


@router.put("/help", responses=_REFUSED)
async def choose_help(session: Session, body: ChooseHelp) -> Written[None]:
    """Your spaces and labels as chosen: what is new is added, what you no longer chose removed, nothing twice."""
    return Written.of(await execute(session, body, actor=Actor.YOU))
