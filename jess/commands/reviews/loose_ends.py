"""
Loose ends (features §10, §11): what the weekly review asks you about.

- `number`: the number of a goal that only you know, when it is time to ask (`numbers`).

- `no_step`: a project of yours nothing is left to do in, that isn't done. Three at most, those you said could wait last
  time coming last.
- `never`: something you never get to (`jess.commands.slow_burn`), as many as you take on in a week, while fewer than
  you want under way at once are. Passed over at three reviews, it is `in_the_way` instead.

They are found once, as the review opens. One that settled itself since isn't asked. A goals review asks in the same way
about what stalled (`goals.stalled`). Nothing is asked about a space that is off.
"""

import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.goals.views import GoalNumber, Goals, read_all
from jess.commands.items.common import OPEN_STATUSES, ItemRef, Owner, Preset
from jess.commands.items.next_step import NextState, Tree, read_tree
from jess.commands.reviews.asking import ANSWERS, About, LooseEndSaid
from jess.commands.reviews.goals.quarters import Quarters
from jess.commands.reviews.goals.stalled import find_stalled
from jess.commands.reviews.kinds import ReviewKind
from jess.commands.reviews.numbers import find_numbers, unsaid
from jess.commands.reviews.prepared import Prepared, read_prepared
from jess.commands.reviews.rows import off_in, previous
from jess.commands.routines.leaving_out import left_out
from jess.commands.series import clock
from jess.commands.settings import read_settings
from jess.commands.slow_burn.finding import NeverGotTo, never_got_to
from jess.db.item_models import Item
from jess.db.review_models import Review, ReviewQuestion
from jess.db.user import require_user

_MOST_PROJECTS = 3
# Brought up and passed over this often, it isn't a matter of time
_PASSED_OVER = 3


_NEVER = (About.NEVER, About.IN_THE_WAY)
WITH_A_STEP = (LooseEndSaid.STEP, LooseEndSaid.FIRST_STEP)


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
    # Of a number, or of a goal that stalled: where it is, and where it should be
    goal: GoalNumber | None


async def find_questions(session: AsyncSession, kind: ReviewKind, day: date) -> list[tuple[About, UUID]]:
    """What a review for this day asks about now: of a weekly one, the first of the week it plans."""
    off, goals = await left_out(session, clock.now()), await read_all(session)
    if kind is ReviewKind.GOALS:
        found = find_stalled(goals, Quarters.of(day))
        return [(about, each) for about, each in found if goals.items[each].space_id not in off]
    numbers = [each for each in await find_numbers(session, day) if goals.items[each].space_id not in off]
    return [(About.NUMBER, each) for each in numbers] + await _loose_ends(session, day, off)


async def _loose_ends(session: AsyncSession, week: date, off: frozenset[UUID]) -> list[tuple[About, UUID]]:
    waited = await _said_to_wait(session, week)
    tree = await read_tree(session)
    stuck = [each for each in without_step(tree, waited) if tree.rows[each].space_id not in off]
    projects = [(About.NO_STEP, each) for each in stuck[:_MOST_PROJECTS]]
    asked = {item_id for _, item_id in projects}
    never = [each for each in await never_got_to(session) if each.item.id not in asked]
    settings = await read_settings(session)
    under_way = await _under_way(session, {each.item.id for each in never})
    never = [each for each in never if each.space_id not in off]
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


async def read_loose_ends(session: AsyncSession, review: Review) -> list[QuestionView]:
    """Those you answered, and those that still stand."""
    row = ReviewQuestion
    query = select(row).where(row.review_id == review.id).order_by(row.position)
    rows = (await session.execute(query.execution_options(populate_existing=True))).scalars().all()
    if not rows:
        return []
    tree = await read_tree(session, [each.item_id for each in rows])
    never = {each.item.id: each for each in await never_got_to(session)}
    stands = await _still(session, review, rows, tree, never)
    asked = [each.item_id for each in rows if each.about in _NEVER and each.item_id in tree.rows]
    prepared = await read_prepared(session, tree, asked)
    off, views = await off_in(session, review), []
    for each in rows:
        still = (About(each.about), each.item_id) in stands.questions
        still = still and each.item_id in tree.rows and tree.rows[each.item_id].space_id not in off
        if each.item_id in tree.rows and (each.answer is not None or still):
            views.append(_view(each, tree.rows, never.get(each.item_id), prepared.get(each.item_id), stands.goals))
    return views


@dataclass(frozen=True)
class _Stands:
    questions: set[tuple[About, UUID]]
    # Read only when a question is about one
    goals: Goals | None


async def _still(
    session: AsyncSession, review: Review, rows: Sequence[ReviewQuestion], tree: Tree, never: Collection[UUID]
) -> _Stands:
    """Every question that can still be asked."""
    questions = {(About.NO_STEP, each) for each in without_step(tree)}
    questions |= {(about, each) for about in _NEVER for each in never}
    if all(each.about in (About.NO_STEP, *_NEVER) for each in rows):
        return _Stands(questions, None)
    goals = await read_all(session)
    if review.kind == ReviewKind.GOALS:
        questions |= set(find_stalled(goals, Quarters.of(review.for_day)))
    else:
        questions |= {(About.NUMBER, each) for each in unsaid(goals)}
    return _Stands(questions, goals)


def _view(
    row: ReviewQuestion,
    items: Mapping[UUID, object],
    never: NeverGotTo | None,
    prepared: Prepared | None,
    goals: Goals | None,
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
        never=never if about in _NEVER else None,
        prepared=prepared,
        goal=goals.number(row.item_id) if goals is not None and row.item_id in goals.items else None,
    )


async def taken_on(session: AsyncSession, review_id: UUID) -> list[UUID]:
    """What you said is for next week, and the steps you added: what the objectives suggest next."""
    row = ReviewQuestion
    query = select(row.item_id, row.step_id, row.answer).where(row.review_id == review_id).order_by(row.position)
    found = (await session.execute(query)).all()
    ids = [step_id if said in WITH_A_STEP else item_id for item_id, step_id, said in found if _is_taken(said)]
    return [each for each in ids if each is not None]


def _is_taken(said: str | None) -> bool:
    return said in (LooseEndSaid.NEXT_WEEK, *WITH_A_STEP)
