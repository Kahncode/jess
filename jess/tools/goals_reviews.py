"""
The tools on the goals review (features §10, D208): opened in a chat, and settled there as on its page.

What both reviews have, an answer to a question and the end, is `review_answer` and `review_end` (`jess.tools.reviews`).
"""

from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from jess.commands.coaching.questions import CoachingQuestionView
from jess.commands.goals.measuring import NewMeasure
from jess.commands.layer import Command
from jess.commands.objectives.commands import SuggestedIds
from jess.commands.reviews.goals.closing import AddYearGoal, EndGoal
from jess.commands.reviews.goals.keeping import KeepQuarter, NewObjective
from jess.commands.reviews.goals.making import NewGoal, OneLine
from jess.commands.reviews.goals.next_quarter import NextQuarter, SuggestedObjective
from jess.commands.reviews.goals.quarters import HowItWent, QuarterGoal, YearGoal
from jess.commands.reviews.goals.read import GoalsReviewView, read_goals_review
from jess.commands.reviews.goals.saying import SayHowItWent
from jess.commands.reviews.kinds import ReviewKind
from jess.commands.reviews.opening import OpenReview, open_review
from jess.commands.routines.read import ShownPart
from jess.db.time_models import Run
from jess.outside.sources import Whose, declare
from jess.tools.registry import CHAT_ONLY, Call, Nothing, Result, tool


class _Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GoalsReviewWanted(_Arguments):
    pass


class ObjectiveWent(_Arguments):
    review_id: UUID
    item_id: UUID
    how: HowItWent


class ObjectiveAdded(_Arguments):
    # One of their goals for the year
    goal_id: UUID
    title: OneLine


class QuarterSettled(_Arguments):
    review_id: UUID
    # By the `source_id` of what is suggested
    kept: SuggestedIds = ()
    left: SuggestedIds = ()
    added: tuple[ObjectiveAdded, ...] = ()


class YearGoalEnded(_Arguments):
    review_id: UUID
    item_id: UUID
    how: HowItWent
    # What they want in the year after, in its place. Null: nothing
    after: OneLine | None = None


class YearGoalSet(_Arguments):
    review_id: UUID
    space_id: UUID
    title: OneLine


class GoalsReview(BaseModel):
    """The goals review as a chat needs it."""

    review: GoalsReviewView


for _type in (GoalsReviewView, YearGoal, QuarterGoal, NextQuarter, ShownPart):
    declare(_type, Whose.YOURS)
declare(SuggestedObjective, Whose.ROW)
declare(CoachingQuestionView, Whose.ROW)
declare(NewMeasure, Whose.PART)


@tool(
    "goals_review_open",
    "Open the user's goals review, which comes every three months, or read it where it was left: their goals for the"
    " year, how the last quarter's objectives ended, what stalled, and what to suggest for the next quarter. Go through"
    " it with them one part at a time.",
    GoalsReviewWanted,
    given_to=CHAT_ONLY,
    answers=GoalsReview,
    commands=(OpenReview,),
)
async def open_(call: Call, _: GoalsReviewWanted) -> Result:
    async with call.transaction() as session:
        found = await read_goals_review(session, await open_review(session, ReviewKind.GOALS, call.held.id))
    return Result(f"Opened the goals review that plans from {found.quarter.isoformat()}", GoalsReview(review=found))


async def _run(call: Call, command: Command[None]) -> Result:
    done = await call.execute(command)
    return Result(done.summary or "It is so already", Nothing())


async def _tainted(call: Call) -> bool:
    async with call.transaction() as session:
        return (await session.execute(select(Run.tainted).where(Run.id == call.held.id))).scalar_one()


@tool(
    "goals_review_say",
    "Say how one of the last quarter's objectives ended, as the user told you. One they say was reached is finished.",
    ObjectiveWent,
    given_to=CHAT_ONLY,
    answers=Nothing,
    commands=(SayHowItWent,),
)
async def say(call: Call, wanted: ObjectiveWent) -> Result:
    return await _run(call, SayHowItWent(**wanted.model_dump()))


@tool(
    "goals_review_keep",
    "Set next quarter's objectives as the user said: `kept` and `left` are suggestions, by their `source_id`, and"
    " `added` are their own, each for a goal for the year. Only those they named. Measure one afterwards with"
    " goals_measure, when they say a number.",
    QuarterSettled,
    given_to=CHAT_ONLY,
    answers=Nothing,
    commands=(KeepQuarter,),
)
async def keep(call: Call, wanted: QuarterSettled) -> Result:
    added = tuple(NewObjective(goal_id=each.goal_id, title=each.title) for each in wanted.added)
    fields = {"review_id": wanted.review_id, "kept": wanted.kept, "left": wanted.left}
    return await _run(call, KeepQuarter(**fields, added=added, tainted=await _tainted(call)))


@tool(
    "goals_review_end_goal",
    "End a goal whose year `is_over`, as the user says it went, with the goal they want for the year after in `after`."
    " What is still open for it goes on there. Then set its number with goals_measure.",
    YearGoalEnded,
    given_to=CHAT_ONLY,
    answers=Nothing,
    commands=(EndGoal,),
)
async def end_goal(call: Call, wanted: YearGoalEnded) -> Result:
    after = None if wanted.after is None else NewGoal(title=wanted.after)
    fields = {"review_id": wanted.review_id, "item_id": wanted.item_id, "how": wanted.how}
    return await _run(call, EndGoal(**fields, after=after, tainted=await _tainted(call)))


@tool(
    "goals_review_add_goal",
    "Set a new goal for the next year, in the review that `closes_the_year`, as the user says it. Then set its number"
    " with goals_measure.",
    YearGoalSet,
    given_to=CHAT_ONLY,
    answers=Nothing,
    commands=(AddYearGoal,),
)
async def add_goal(call: Call, wanted: YearGoalSet) -> Result:
    goal = NewGoal(title=wanted.title)
    add = AddYearGoal(review_id=wanted.review_id, space_id=wanted.space_id, goal=goal, tainted=await _tainted(call))
    return await _run(call, add)
