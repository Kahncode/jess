"""
`/api/reviews`: the weekly review (features §10, tech §3.13): read whole, and settled part by part.

It opens at its own time, or in a chat before it; the time itself is its routine's, at `/api/automations`. A part of your
own is a chat, opened at `/api/routines/runs/{run_id}/parts/{part_id}/chat`. 409 `review_over`: it is done, skipped or
replaced, and changes no more.
"""

from http import HTTPStatus
from typing import Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor, Command, execute
from jess.commands.objectives.commands import SuggestedIds
from jess.commands.planning.runs import PlanRunView
from jess.commands.reviews.answering import AnswerQuestion, LooseEndAnswer
from jess.commands.reviews.ending import FinishReview, SkipReview
from jess.commands.reviews.kinds import ReviewKind
from jess.commands.reviews.last_week import CorrectLastWeek, How
from jess.commands.reviews.next_week import KeepObjectives
from jess.commands.reviews.parts import StoppedAt, stop_at
from jess.commands.reviews.planning import plan_the_week
from jess.commands.reviews.read import WeeklyReviewView, read_one, read_review
from jess.commands.reviews.rows import latest

router = APIRouter(prefix="/reviews", tags=["reviews"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such review, or nothing such in it"},
    HTTPStatus.CONFLICT: {"description": "Refused: `review_over`, `answered_already`, `closed`, `open_items`"},
}


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ObjectiveCorrected(_Body):
    how: How


class Kept(_Body):
    kept: SuggestedIds = ()
    left: SuggestedIds = ()


async def _run(session: Session, command: Command[None]) -> Written[WeeklyReviewView]:
    """What you settled, and the review as it is now."""
    review_id: UUID = getattr(command, "review_id")  # noqa: B009 - every command of a review names it
    done = await execute(session, command, actor=Actor.YOU)
    return Written.of(done).showing(await read_one(session, review_id))


@router.get("/latest")
async def get_latest_review(session: Session) -> WeeklyReviewView | None:
    """The one that is open, or else the last. None before the first."""
    found = await latest(session, ReviewKind.WEEKLY)
    return None if found is None else await read_review(session, found)


@router.get("/{review_id}", responses=_REFUSED)
async def get_review(session: Session, review_id: UUID) -> WeeklyReviewView:
    return await read_one(session, review_id)


@router.put("/{review_id}/at", responses=_REFUSED, status_code=HTTPStatus.NO_CONTENT)
async def put_where_you_are(session: Session, review_id: UUID, body: StoppedAt) -> None:
    """The part you are at, to go on from on any device."""
    await stop_at(session, ReviewKind.WEEKLY, review_id, body.part_id)


@router.put("/{review_id}/last-week/{item_id}", responses=_REFUSED)
async def correct_last_week(
    session: Session, review_id: UUID, item_id: UUID, body: ObjectiveCorrected
) -> Written[WeeklyReviewView]:
    """What you say came of an objective. A task you say is done is finished, and one you say isn't is open again."""
    return await _run(session, CorrectLastWeek(review_id=review_id, item_id=item_id, how=body.how))


@router.post("/{review_id}/questions/{question_id}", responses=_REFUSED)
async def answer_question(
    session: Session, review_id: UUID, question_id: UUID, body: LooseEndAnswer
) -> Written[WeeklyReviewView]:
    """
    One of its `answers`. `step`, the title of a task to add, goes with `step` and `first_step`.

    `value`, where a goal's number is, goes with `said`: it is a reading.
    """
    answer = AnswerQuestion(review_id=review_id, question_id=question_id, **body.model_dump())
    return await _run(session, answer)


@router.post("/{review_id}/objectives", responses=_REFUSED)
async def keep_objectives(session: Session, review_id: UUID, body: Kept) -> Written[WeeklyReviewView]:
    """Those kept are chosen for the week; those left aren't, nor suggested at the next review."""
    return await _run(session, KeepObjectives(review_id=review_id, kept=body.kept, left=body.left))


@router.post("/{review_id}/plan", status_code=HTTPStatus.ACCEPTED, responses=_REFUSED)
async def plan_my_week(session: Session, review_id: UUID) -> PlanRunView:
    """Plan its week, or give the run under way. Its end is told as `plan_runs` in the live stream."""
    return await plan_the_week(session, review_id)


@router.post("/{review_id}/done", responses=_REFUSED)
async def finish_review(session: Session, review_id: UUID) -> Written[WeeklyReviewView]:
    return await _run(session, FinishReview(review_id=review_id))


@router.post("/{review_id}/skip", responses=_REFUSED)
async def skip_review(session: Session, review_id: UUID) -> Written[WeeklyReviewView]:
    """No review for that week. The next one comes at its own time."""
    return await _run(session, SkipReview(review_id=review_id))
