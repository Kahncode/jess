"""
Loose ends (features §10, §11): what the review asks you about.

- `no_step`: a project of yours nothing is left to do in, that isn't done. Three at most, those you said could wait last
  time coming last.
- `never`: something you never get to (`jess.commands.slow_burn`), as many as you take on in a week, while fewer than
  you want under way at once are. Passed over at three reviews, it is `in_the_way` instead.

They are found once, as the review opens. One that settled itself since isn't asked.
"""

import uuid
from collections.abc import Callable, Mapping
from datetime import date
from typing import Self
from uuid import UUID

from pydantic import BaseModel, model_validator
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import OPEN_STATUSES, ItemRef, Owner, Preset, Title, get_item, quoted
from jess.commands.items.create import CreateItem
from jess.commands.items.lifecycle import Complete
from jess.commands.items.next_step import NextState, Tree, read_tree
from jess.commands.layer import Command, CommandError, Done, NotFoundError
from jess.commands.reviews.asking import ANSWERS, About, LooseEndSaid
from jess.commands.reviews.prepared import Prepared, read_prepared
from jess.commands.reviews.rows import get_open, previous
from jess.commands.settings import read_settings
from jess.commands.slow_burn.commands import LeaveAlone, PassOver, start_again
from jess.commands.slow_burn.finding import NeverGotTo, never_got_to
from jess.db.item_models import Item
from jess.db.review_models import ReviewQuestion, WeeklyReview
from jess.db.user import require_user

_MOST_PROJECTS = 3
# Brought up and passed over this often, it isn't a matter of time
_PASSED_OVER = 3


_WITH_A_STEP = (LooseEndSaid.STEP, LooseEndSaid.FIRST_STEP)


class QuestionView(BaseModel):
    id: UUID
    about: About
    item: ItemRef
    # What it is in
    parent: ItemRef | None
    # What can be answered
    answers: list[LooseEndSaid]
    answer: LooseEndSaid | None
    # The step you added
    step: ItemRef | None
    # Of what you never get to: since when, what is left, when to start. None once you got to it
    never: NeverGotTo | None
    # What Jess prepared on it, and what is left for you
    prepared: Prepared | None


class WrongAnswerError(CommandError):
    status = 422
    code = "wrong_answer"

    def __init__(self) -> None:
        super().__init__("That isn't an answer to this question")


class AnsweredAlreadyError(CommandError):
    code = "answered_already"

    def __init__(self) -> None:
        super().__init__("You answered this already: undo it to answer again")


class QuestionNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("The review has no such question")


async def find_questions(session: AsyncSession, week: date) -> list[tuple[About, UUID]]:
    """What a review of this week asks about now."""
    waited = await _said_to_wait(session, week)
    projects = [(About.NO_STEP, each) for each in without_step(await read_tree(session), waited)[:_MOST_PROJECTS]]
    asked = {item_id for _, item_id in projects}
    never = [each for each in await never_got_to(session) if each.item.id not in asked]
    settings = await read_settings(session)
    under_way = await _under_way(session, {each.item.id for each in never})
    room = max(0, min(settings.slow_burn_a_week, settings.slow_burn_under_way - under_way))
    return projects + [
        (About.IN_THE_WAY if each.passed_over >= _PASSED_OVER else About.NEVER, each.item.id) for each in never[:room]
    ]


def without_step(tree: Tree, last: frozenset[UUID] = frozenset()) -> list[UUID]:
    """The projects of yours with nothing left to do that aren't done, the oldest first, but `last` after the others."""

    def asks(item_id: UUID) -> bool:
        row = tree.rows[item_id]
        if row.preset != Preset.PROJECT or row.status not in OPEN_STATUSES or row.owner == Owner.JESS:
            return False
        if tree.is_held(item_id) or any(tree.rows[each].jess_paused for each in tree.line(item_id)):
            return False
        step = tree.next_step(item_id)
        return step is None or step.state is NextState.NONE

    return sorted((each for each in tree.rows if asks(each)), key=lambda each: (each in last, each))


async def _said_to_wait(session: AsyncSession, week: date) -> frozenset[UUID]:
    if (before := await previous(session, week)) is None:
        return frozenset()
    row = ReviewQuestion
    query = select(row.item_id).where(row.review_id == before.id, row.answer == LooseEndSaid.WAIT)
    return frozenset((await session.execute(query)).scalars())


async def _under_way(session: AsyncSession, quiet_again: set[UUID]) -> int:
    """What you took on at a review and still work on: open, and not gone quiet again."""
    row = ReviewQuestion
    taken = select(row.item_id).join(Item, Item.id == row.item_id).where(Item.status.in_(OPEN_STATUSES))
    ids = set(
        (
            await session.execute(taken.where(row.answer.in_((LooseEndSaid.NEXT_WEEK, LooseEndSaid.FIRST_STEP))))
        ).scalars()
    )
    return len(ids - quiet_again)


async def ask(session: AsyncSession, review_id: UUID, questions: list[tuple[About, UUID]]) -> None:
    """In the command that opens the review."""
    if not questions:
        return
    kept = {"user_id": await require_user(session), "review_id": review_id}
    rows = [
        {"id": uuid.uuid7(), "position": position, "about": about, "item_id": item_id} | kept
        for position, (about, item_id) in enumerate(questions)
    ]
    await session.execute(insert(ReviewQuestion), rows)


async def read_loose_ends(session: AsyncSession, review: WeeklyReview) -> list[QuestionView]:
    """Those you answered, and those that still stand."""
    row = ReviewQuestion
    query = select(row).where(row.review_id == review.id).order_by(row.position)
    rows = (await session.execute(query.execution_options(populate_existing=True))).scalars().all()
    if not rows:
        return []
    tree = await read_tree(session, [each.item_id for each in rows])
    stands = frozenset(without_step(tree))
    never = {each.item.id: each for each in await never_got_to(session)}
    asked = [each.item_id for each in rows if each.about != About.NO_STEP and each.item_id in tree.rows]
    prepared = await read_prepared(session, tree, asked)
    views = []
    for each in rows:
        settled = each.item_id not in (stands if each.about == About.NO_STEP else never)
        if each.item_id in tree.rows and (each.answer is not None or not settled):
            views.append(_view(each, tree.rows, never.get(each.item_id), prepared.get(each.item_id)))
    return views


def _view(
    row: ReviewQuestion, items: Mapping[UUID, object], never: NeverGotTo | None, prepared: Prepared | None
) -> QuestionView:
    def ref(item_id: UUID | None) -> ItemRef | None:
        found = None if item_id is None else items.get(item_id)
        return None if found is None else ItemRef.model_validate(found, from_attributes=True)

    item, about = ref(row.item_id), About(row.about)
    assert item is not None  # noqa: S101 - what `read_loose_ends` checks
    return QuestionView(
        id=row.id,
        about=about,
        item=item,
        parent=ref(getattr(items[row.item_id], "parent_id", None)),
        answers=list(ANSWERS[about]),
        answer=None if row.answer is None else LooseEndSaid(row.answer),
        step=ref(row.step_id),
        never=None if about is About.NO_STEP else never,
        prepared=prepared,
    )


async def taken_on(session: AsyncSession, review_id: UUID) -> list[UUID]:
    """What you said is for next week, and the steps you added: what the objectives suggest next."""
    row = ReviewQuestion
    query = select(row.item_id, row.step_id, row.answer).where(row.review_id == review_id).order_by(row.position)
    found = (await session.execute(query)).all()
    ids = [step_id if said in _WITH_A_STEP else item_id for item_id, step_id, said in found if _is_taken(said)]
    return [each for each in ids if each is not None]


def _is_taken(said: str | None) -> bool:
    return said in (LooseEndSaid.NEXT_WEEK, *_WITH_A_STEP)


class LooseEndAnswer(BaseModel):
    answer: LooseEndSaid
    # The step to add, for the answers that add one
    step: Title | None = None

    @model_validator(mode="after")
    def _with_step(self) -> Self:
        if (self.step is not None) != (self.answer in _WITH_A_STEP):
            msg = "A step goes with the answers that add one"
            raise ValueError(msg)
        return self


class AnswerQuestion(Command[None], LooseEndAnswer):
    """
    Your answer to one of the review's questions, and what it does.

    What you take on for next week isn't chosen by it: it is suggested with next week's objectives.
    """

    command = "reviews.answer"
    review_id: UUID
    question_id: UUID
    tainted: bool = False

    async def apply(self, session: AsyncSession) -> Done[None]:
        review, row = await get_open(session, self.review_id), ReviewQuestion
        this = select(row).where(row.id == self.question_id, row.review_id == review.id)
        found = (await session.execute(this.execution_options(populate_existing=True))).scalar_one_or_none()
        if found is None:
            raise QuestionNotFoundError
        if self.answer not in ANSWERS[About(found.about)]:
            raise WrongAnswerError
        if found.answer is not None:
            raise AnsweredAlreadyError
        item = await get_item(session, found.item_id)
        step_id = await self._carry_out(session, item.id)
        if found.about == About.IN_THE_WAY and self.answer is not LooseEndSaid.LEAVE_ALONE:
            await start_again(session, item.id)
        kept = update(row).where(row.id == found.id).values(answer=self.answer, step_id=step_id)
        await session.execute(kept)
        said = _WORDS[self.answer](self.step or "")
        return Done(f"{quoted(item.title)}, in the weekly review: {said}", None, space_id=item.space_id)

    async def _carry_out(self, session: AsyncSession, item_id: UUID) -> UUID | None:
        """The step it added, if any."""
        if self.step is not None:
            step = await CreateItem(title=self.step, parent_id=item_id, tainted=self.tainted).apply(session)
            return step.value.id
        if self.answer is LooseEndSaid.DONE:
            await Complete(item_id=item_id).apply(session)
        elif self.answer is LooseEndSaid.NOT_NEXT_WEEK:
            await PassOver(item_id=item_id).apply(session)
        elif self.answer is LooseEndSaid.LEAVE_ALONE:
            await LeaveAlone(item_id=item_id).apply(session)
        return None

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.reviews.examples import example_review  # noqa: PLC0415 - examples open a review

        found = await example_review(session)
        return cls(
            review_id=found.review_id, question_id=found.question, answer=LooseEndSaid.STEP, step="Ask for two quotes"
        )


_WORDS: dict[LooseEndSaid, Callable[[str], str]] = {
    LooseEndSaid.WAIT: lambda _: "it can wait",
    LooseEndSaid.STEP: lambda step: f"next is {quoted(step)}",
    LooseEndSaid.DONE: lambda _: "it is done",
    LooseEndSaid.NEXT_WEEK: lambda _: "for next week",
    LooseEndSaid.NOT_NEXT_WEEK: lambda _: "not next week",
    LooseEndSaid.LEAVE_ALONE: lambda _: "left alone",
    LooseEndSaid.FIRST_STEP: lambda step: f"it starts with {quoted(step)}",
    LooseEndSaid.AVOIDING: lambda _: "you're avoiding it",
    LooseEndSaid.SOMETHING_ELSE: lambda _: "something else takes over",
}
