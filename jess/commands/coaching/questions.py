"""
What the coaching asked, one question at most each time, and your answer.

A yes does what it says, and nothing else: a day's limit for that week alone, or an objective of it, in the same change
set as the answer, so one undo takes both back. A rule changes only on your tap (D93), so no run may answer.
"""

import uuid
from collections.abc import Collection
from datetime import date, timedelta
from typing import Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.coaching.trying import Try, limit_for
from jess.commands.injection.origins import outside_items
from jess.commands.items.common import ItemRef, Mode
from jess.commands.items.create import example_item
from jess.commands.layer import Command, CommandError, Done, NotFoundError
from jess.commands.objectives.commands import ChooseForWeek
from jess.commands.scheduling.kinds import LimitDayRule
from jess.commands.scheduling.rules import AddRule, NewRule
from jess.commands.series import clock
from jess.db.coaching_models import CoachingQuestion
from jess.db.item_models import Item
from jess.db.routine_models import RoutineRun, RoutineRunPart
from jess.db.user import require_user

_WEEK = timedelta(days=7)


class NoSuchQuestionError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such question")


class AnsweredAlreadyError(CommandError):
    code = "answered_already"

    def __init__(self) -> None:
        super().__init__("You answered this one already: undo that first")


class WeekOverError(CommandError):
    code = "week_over"

    def __init__(self) -> None:
        super().__init__("That week is over, so there is nothing left to try in it")


class CoachingQuestionView(BaseModel):
    id: UUID
    # In words, but for its week
    text: str
    # The only week a yes changes, by its first day
    week: date
    # What a yes adds: one of the two
    rule: NewRule | None
    item: ItemRef | None
    answer: Literal["yes", "no"] | None
    # The item's title, which the text quotes, is someone else's words
    untrusted: bool


async def keep_question(session: AsyncSession, part_id: UUID, asked: Try) -> None:
    values = {"id": uuid.uuid7(), "user_id": await require_user(session), "part_id": part_id, "week": asked.week}
    await session.execute(insert(CoachingQuestion).values(**values, **_columns(asked)))


def _columns(asked: Try) -> dict[str, Any]:
    if asked.rule is None:
        assert asked.item is not None  # noqa: S101 - one of the two
        return {"about": "objective", "item_id": asked.item.id}
    limit = asked.rule.parameters
    assert isinstance(limit, LimitDayRule)  # noqa: S101 - `limit_for` makes no other
    weekday = limit.days[0] if limit.days else None
    of = {"minutes": limit.minutes, "tasks": limit.tasks, "weekday": weekday, "mode": asked.rule.applies_to.mode}
    return {"about": "limit"} | of


def _asked(row: CoachingQuestion, title: str | None) -> Try:
    if row.item_id is not None:
        return Try(row.week, item=ItemRef(id=row.item_id, title=title or ""))
    mode = Mode(row.mode) if row.mode else None
    return limit_for(row.week, minutes=row.minutes, tasks=row.tasks, weekday=row.weekday, mode=mode)


async def questions_of(session: AsyncSession, part_ids: Collection[UUID]) -> dict[UUID, CoachingQuestionView]:
    """By the part each was asked in."""
    query = select(CoachingQuestion, Item.title).outerjoin(Item, Item.id == CoachingQuestion.item_id)
    query = query.where(CoachingQuestion.part_id.in_(part_ids)).execution_options(populate_existing=True)
    found = (await session.execute(query)).all()
    outside = await outside_items(session, {row.item_id for row, _title in found if row.item_id})
    return {row.part_id: _view(row, title, untrusted=row.item_id in outside) for row, title in found}


def _view(row: CoachingQuestion, title: str | None, *, untrusted: bool) -> CoachingQuestionView:
    asked, answer = _asked(row, title), None if row.answer is None else "yes" if row.answer == "yes" else "no"
    of = {"id": row.id, "week": row.week, "answer": answer, "untrusted": untrusted}
    return CoachingQuestionView(**of, text=asked.text, rule=asked.rule, item=asked.item)


class AnswerCoaching(Command[None]):
    """A yes adds the limit for that week alone, or chooses the objective; a no is only kept."""

    command = "coaching.answer"
    question_id: UUID
    yes: bool

    async def apply(self, session: AsyncSession) -> Done[None]:
        query = select(CoachingQuestion).where(CoachingQuestion.id == self.question_id).with_for_update()
        row = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
        if row is None:
            raise NoSuchQuestionError
        if row.answer is not None:
            raise AnsweredAlreadyError
        if row.week + _WEEK <= clock.now().astimezone(await zone_or_utc(session)).date():
            raise WeekOverError
        said = update(CoachingQuestion).where(CoachingQuestion.id == row.id)
        await session.execute(said.values(answer="yes" if self.yes else "no"))
        if not self.yes:
            return Done("Left the week as it is", None)
        asked = _asked(row, None)
        if asked.rule is not None:
            done = await AddRule(**dict(asked.rule)).apply(session)
        else:
            assert asked.item is not None  # noqa: S101 - one of the two
            done = await ChooseForWeek(item_ids=(asked.item.id,), week=asked.week).apply(session)
        return Done(done.summary, None, space_id=done.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.runs.leases import NewRun, RunKind, open_run  # noqa: PLC0415 - an example alone opens a run

        item, user_id = await example_item(session, "Write the quote"), await require_user(session)
        run_id, part_id = await open_run(session, NewRun(RunKind.MODEL, "background")), uuid.uuid7()
        kept = {"run_id": run_id, "user_id": user_id}
        await session.execute(insert(RoutineRun).values(routine_id=uuid.uuid7(), name="Weekly review", **kept))
        part = {"id": part_id, "part_id": uuid.uuid7(), "position": 0, "kind": "coaching", "name": "Coaching"}
        await session.execute(insert(RoutineRunPart).values(**part, state="shown", rows=[], **kept))
        week = clock.now().date() + _WEEK
        await keep_question(session, part_id, Try(week, item=ItemRef(id=item.id, title=item.title)))
        query = select(CoachingQuestion.id).where(CoachingQuestion.part_id == part_id)
        return cls(question_id=(await session.execute(query)).scalar_one(), yes=True)
