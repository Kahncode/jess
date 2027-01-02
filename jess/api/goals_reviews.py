"""
`/api/goals-reviews`: the goals review, every three months (features §10, tech §3.13, D208).

It is read whole, and settled part by part. It works as the weekly review (`jess.api.reviews`): its time is its routine's, at `/api/automations`, and 409
`review_over` says that it is done, skipped or replaced.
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
from jess.commands.reviews.answering import AnswerQuestion, LooseEndAnswer
from jess.commands.reviews.ending import FinishReview, SkipReview
from jess.commands.reviews.goals.closing import AddYearGoal, EndGoal
from jess.commands.reviews.goals.keeping import KeepQuarter, Objectives
from jess.commands.reviews.goals.making import NewGoal
from jess.commands.reviews.goals.quarters import HowItWent
from jess.commands.reviews.goals.read import GoalsReviewView, read_goals_review, read_one_goals_review
from jess.commands.reviews.goals.saying import SayHowItWent
from jess.commands.reviews.kinds import ReviewKind
from jess.commands.reviews.parts import StoppedAt, stop_at
from jess.commands.reviews.rows import latest

router = APIRouter(prefix="/goals-reviews", tags=["reviews"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such goals review, or nothing such in it"},
    HTTPStatus.CONFLICT: {"description": "Refused: `review_over`, `answered_already`, `not_over`, `not_the_last`"},
}


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ObjectiveEnded(_Body):
    how: HowItWent


class QuarterKept(_Body):
    # By the `source_id` of what is suggested
    kept: SuggestedIds = ()
    left: SuggestedIds = ()
    # Your own, each for one of your goals for the year
    added: Objectives = ()


class GoalEnded(_Body):
    how: HowItWent
    # The goal for the year after, in its place
    after: NewGoal | None = None


class YearGoalAdded(_Body):
    space_id: UUID
    goal: NewGoal


async def _run(session: Session, review_id: UUID, command: Command[None]) -> Written[GoalsReviewView]:
    """What you settled, and the review as it is now. One of the other kind isn't there, and nothing is kept."""
    done = await execute(session, command, actor=Actor.YOU)
    return Written.of(done).showing(await read_one_goals_review(session, review_id))


@router.get("/latest")
async def get_latest_goals_review(session: Session) -> GoalsReviewView | None:
    """The one that is open, or else the last. None before the first."""
    found = await latest(session, ReviewKind.GOALS)
    return None if found is None else await read_goals_review(session, found)


@router.get("/{review_id}", responses=_REFUSED)
async def get_goals_review(session: Session, review_id: UUID) -> GoalsReviewView:
    return await read_one_goals_review(session, review_id)


@router.put("/{review_id}/at", responses=_REFUSED, status_code=HTTPStatus.NO_CONTENT)
async def put_where_you_are_in_goals(session: Session, review_id: UUID, body: StoppedAt) -> None:
    """The part you are at, to go on from on any device."""
    await stop_at(session, ReviewKind.GOALS, review_id, body.part_id)


@router.put("/{review_id}/last-quarter/{item_id}", responses=_REFUSED)
async def say_how_an_objective_went(
    session: Session, review_id: UUID, item_id: UUID, body: ObjectiveEnded
) -> Written[GoalsReviewView]:
    """Your word in the place of what was found. One reached is finished, and one you say isn't is open again."""
    return await _run(session, review_id, SayHowItWent(review_id=review_id, item_id=item_id, how=body.how))


@router.post("/{review_id}/questions/{question_id}", responses=_REFUSED)
async def answer_what_stalled(
    session: Session, review_id: UUID, question_id: UUID, body: LooseEndAnswer
) -> Written[GoalsReviewView]:
    """One of its `answers`. `step`, the title of a task to add, goes with `step`. `give_up` drops the goal."""
    answer = AnswerQuestion(review_id=review_id, question_id=question_id, **body.model_dump())
    return await _run(session, review_id, answer)


@router.post("/{review_id}/next-quarter", responses=_REFUSED)
async def keep_next_quarter(session: Session, review_id: UUID, body: QuarterKept) -> Written[GoalsReviewView]:
    """Those kept and added are objectives of the quarter, for a goal of the year. Those left aren't suggested again."""
    keep = KeepQuarter(review_id=review_id, kept=body.kept, left=body.left, added=body.added)
    return await _run(session, review_id, keep)


@router.post("/{review_id}/year/{item_id}", responses=_REFUSED)
async def end_a_year_goal(
    session: Session, review_id: UUID, item_id: UUID, body: GoalEnded
) -> Written[GoalsReviewView]:
    """A goal whose year `is_over` ends. What is still open for it goes on in `after`, when there is one."""
    end = EndGoal(review_id=review_id, item_id=item_id, how=body.how, after=body.after)
    return await _run(session, review_id, end)


@router.post("/{review_id}/next-year", responses=_REFUSED)
async def add_a_year_goal(session: Session, review_id: UUID, body: YearGoalAdded) -> Written[GoalsReviewView]:
    """A new goal for the next year, in the review that `closes_the_year`."""
    return await _run(session, review_id, AddYearGoal(review_id=review_id, space_id=body.space_id, goal=body.goal))


@router.post("/{review_id}/done", responses=_REFUSED)
async def finish_goals_review(session: Session, review_id: UUID) -> Written[GoalsReviewView]:
    """The goals whose year is over and that you didn't end yourself end with it, each as it went."""
    return await _run(session, review_id, FinishReview(review_id=review_id))


@router.post("/{review_id}/skip", responses=_REFUSED)
async def skip_goals_review(session: Session, review_id: UUID) -> Written[GoalsReviewView]:
    """No review this time. The next one comes at its own."""
    return await _run(session, review_id, SkipReview(review_id=review_id))
