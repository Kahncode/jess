"""Your answer to one of a review's questions (`loose_ends`), and what it does."""

from collections.abc import Callable
from typing import Self
from uuid import UUID

from pydantic import BaseModel, model_validator
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.goals.common import Number, plain_number
from jess.commands.goals.readings import AddReading
from jess.commands.goals.views import read_all
from jess.commands.items.common import Title, get_item, quoted
from jess.commands.items.create import CreateItem
from jess.commands.items.lifecycle import Complete, Drop
from jess.commands.layer import Command, CommandError, Done, NotFoundError
from jess.commands.reviews.asking import ANSWERS, About, LooseEndSaid
from jess.commands.reviews.kinds import ReviewKind, name_of
from jess.commands.reviews.loose_ends import WITH_A_STEP
from jess.commands.reviews.numbers import same_number
from jess.commands.reviews.rows import get_open
from jess.commands.slow_burn.commands import LeaveAlone, PassOver, start_again
from jess.db.review_models import ReviewQuestion


class QuestionNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("The review has no such question")


class AnsweredAlreadyError(CommandError):
    code = "answered_already"

    def __init__(self) -> None:
        super().__init__("You answered this already: undo it to answer again")


class WrongAnswerError(CommandError):
    status = 422
    code = "wrong_answer"

    def __init__(self) -> None:
        super().__init__("That isn't an answer to this question")


class LooseEndAnswer(BaseModel):
    answer: LooseEndSaid
    # The step to add, for the answers that add one
    step: Title | None = None
    # What the number is, for `said`
    value: Number | None = None

    @model_validator(mode="after")
    def _with_step(self) -> Self:
        if (self.step is not None) != (self.answer in WITH_A_STEP):
            msg = "A step goes with the answers that add one"
            raise ValueError(msg)
        if (self.value is not None) != (self.answer is LooseEndSaid.SAID):
            msg = "A value goes with the answer that says what the number is"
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
        said = _WORDS[self.answer](self.step or ("" if self.value is None else plain_number(self.value)))
        return Done(
            f"{quoted(item.title)}, in the {name_of(ReviewKind(review.kind))}: {said}", None, space_id=item.space_id
        )

    async def _carry_out(self, session: AsyncSession, item_id: UUID) -> UUID | None:
        """The step it added, if any."""
        if self.step is not None:
            step = await CreateItem(title=self.step, parent_id=item_id, tainted=self.tainted).apply(session)
            return step.value.id
        if self.value is not None:
            # An objective made from this goal has the same number: it is asked once
            for each in (item_id, *same_number(await read_all(session), item_id)):
                await AddReading(item_id=each, value=self.value).apply(session)
        elif self.answer is LooseEndSaid.GIVE_UP:
            await Drop(item_id=item_id).apply(session)
        elif self.answer is LooseEndSaid.DONE:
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
    LooseEndSaid.SAID: lambda value: f"it is at {value}",
    LooseEndSaid.GIVE_UP: lambda _: "you give it up",
}
