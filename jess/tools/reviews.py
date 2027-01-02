"""
The tools on the weekly review (features §10): opened in a chat, and settled there as on its page.

It is one review, wherever it is done: what you say in the chat is kept in it, and it stays open until you end it.
"""

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from jess.commands.decisions.raising import RaiseDecision
from jess.commands.goals.views import GoalView
from jess.commands.layer import Actor, Command, execute
from jess.commands.objectives.commands import SuggestedIds
from jess.commands.planning.cards import ClosePlanCards
from jess.commands.planning.replanning import plan
from jess.commands.planning.runs import PlanRunStatus, read_run
from jess.commands.planning.writing import WritePlan
from jess.commands.reviews.answering import AnswerQuestion, LooseEndAnswer
from jess.commands.reviews.ending import FinishReview, SkipReview
from jess.commands.reviews.kinds import ReviewKind
from jess.commands.reviews.last_week import CorrectLastWeek, How, LastWeekObjective
from jess.commands.reviews.loose_ends import QuestionView
from jess.commands.reviews.next_week import KeepObjectives, NextWeek, Suggested
from jess.commands.reviews.opening import OpenReview, open_review
from jess.commands.reviews.planning import plan_in_run
from jess.commands.reviews.prepared import Prepared
from jess.commands.reviews.read import read_review
from jess.commands.reviews.rows import ReviewState, get_open
from jess.commands.slow_burn.finding import NeverGotTo
from jess.db.time_models import Run
from jess.outside.sources import Whose, declare
from jess.tools.plans import Replanned
from jess.tools.registry import CHAT_ONLY, Call, Nothing, Result, tool


class _Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoArguments(_Arguments):
    pass


class Review(BaseModel):
    """The review as a chat needs it. What did not fit in its plan is read with `plan_read`."""

    id: UUID
    state: ReviewState
    # The first day of the week it plans
    week: date
    last_week: list[LastWeekObjective]
    # The goals it is time to look at, how each goes
    goals: list[GoalView]
    loose_ends: list[QuestionView]
    next_week: NextWeek
    planned: bool


class Corrected(_Arguments):
    review_id: UUID
    item_id: UUID
    how: How


class QuestionAnswered(_Arguments, LooseEndAnswer):
    review_id: UUID
    question_id: UUID


class ObjectivesKept(_Arguments):
    review_id: UUID
    kept: SuggestedIds = ()
    left: SuggestedIds = ()


class OfReview(_Arguments):
    review_id: UUID


class Ended(OfReview):
    how: Literal["done", "skipped"]


for _type in (Review, LastWeekObjective, QuestionView, NextWeek, Suggested, NeverGotTo):
    declare(_type, Whose.YOURS)
declare(Prepared, Whose.ROW)


@tool(
    "review_open",
    "Open the user's weekly review, or read it where it was left: what came of last week's objectives, how their goals"
    " go, the loose ends to ask about, and what to suggest for next week. Go through it with them one part at a time.",
    NoArguments,
    given_to=CHAT_ONLY,
    answers=Review,
    commands=(OpenReview,),
)
async def open_(call: Call, _: NoArguments) -> Result:
    async with call.transaction() as session:
        found = await read_review(session, await open_review(session, ReviewKind.WEEKLY, call.held.id))
    run = found.plan.run
    review = Review(
        id=found.id,
        state=found.state,
        week=found.week,
        last_week=found.objectives,
        goals=found.goals,
        loose_ends=found.loose_ends,
        next_week=found.next_week,
        planned=run is not None and run.status is PlanRunStatus.PLANNED and not run.undone,
    )
    return Result(f"Opened the weekly review for the week of {found.week.isoformat()}", review)


async def _run(call: Call, command: Command[None]) -> Result:
    done = await call.execute(command)
    return Result(done.summary or "It is so already", Nothing())


@tool(
    "review_correct",
    "Say what came of one of last week's objectives, as the user told you. A task they say is done is finished.",
    Corrected,
    given_to=CHAT_ONLY,
    answers=Nothing,
    commands=(CorrectLastWeek,),
)
async def correct(call: Call, wanted: Corrected) -> Result:
    return await _run(call, CorrectLastWeek(**wanted.model_dump()))


@tool(
    "review_answer",
    "Keep the user's answer to one of the questions of the weekly or the goals review, one of its `answers`. `step` goes"
    " with `step` and `first_step`: what to do next, in their words. `value` goes with `said`: where the number is.",
    QuestionAnswered,
    given_to=CHAT_ONLY,
    answers=Nothing,
    commands=(AnswerQuestion,),
)
async def answer(call: Call, wanted: QuestionAnswered) -> Result:
    async with call.transaction() as session:
        tainted = (await session.execute(select(Run.tainted).where(Run.id == call.held.id))).scalar_one()
        done = await execute(session, AnswerQuestion(**wanted.model_dump(), tainted=tainted), actor=Actor.JESS)
    return Result(done.summary or "It is so already", Nothing())


@tool(
    "review_keep_objectives",
    "Choose next week's objectives as the user said: `kept` are chosen, `left` are taken out and not suggested the week"
    " after. Only those they named: a suggestion they said nothing about is in neither.",
    ObjectivesKept,
    given_to=CHAT_ONLY,
    answers=Nothing,
    commands=(KeepObjectives,),
)
async def keep(call: Call, wanted: ObjectivesKept) -> Result:
    return await _run(call, KeepObjectives(**wanted.model_dump()))


@tool(
    "review_plan",
    "Plan the review's week, once the user said so: the solver places its tasks, and they are written to the Jess"
    " calendar.",
    OfReview,
    given_to=CHAT_ONLY,
    answers=Replanned,
    commands=(WritePlan, ClosePlanCards, RaiseDecision),
)
async def plan_week(call: Call, wanted: OfReview) -> Result:
    async with call.transaction() as session:
        run_id = await plan_in_run(session, wanted.review_id, call.held.id)
    await plan(call.work, call.held.client, run_id, call.clock)
    async with call.transaction() as session:
        ended = await read_run(session, run_id)
    assert ended is not None  # noqa: S101 - written above
    said = "Planned the week" if ended.status is PlanRunStatus.PLANNED else "Nothing was planned"
    return Result(said, Replanned(result=ended.result, refusal=ended.refusal))


@tool(
    "review_end",
    "End the weekly or the goals review, once the user says it is done, or that they skip it this time. Done, a goals"
    " review ends the goals whose year is over.",
    Ended,
    given_to=CHAT_ONLY,
    answers=Nothing,
    commands=(FinishReview, SkipReview),
)
async def end(call: Call, wanted: Ended) -> Result:
    async with call.transaction() as session:
        await get_open(session, wanted.review_id)
    how = FinishReview if wanted.how == "done" else SkipReview
    return await _run(call, how(review_id=wanted.review_id))
