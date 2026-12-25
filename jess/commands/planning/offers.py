"""
What a card about the plan offers (features §7, D86): other times, or the ways out of what doesn't fit.

It is kept with the card (`decisions.about`), so its yes does what it showed.

Pure functions on what was gathered. Nothing here moves anything.
"""

from collections.abc import Collection, Sequence
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from jess.commands.planning.beside import (
    Conflict,
    Hold,
    Places,
    is_free,
    left_to_plan,
    make_room,
    place_block,
    place_task,
    trips_beside,
)
from jess.commands.planning.blocks import BlockNow
from jess.commands.planning.gathering import Gathered, task_block
from jess.commands.planning.result import DidNotFit, WayOutKind, When
from jess.commands.planning.writing import Changes
from jess.commands.scheduling import spans
from jess.commands.series.rules import comes_at
from jess.solver.types import NotPlaced, Priority, TaskBlock, Within

_DAY = timedelta(days=1)
# The days shown beside what doesn't fit
_MOST_DAYS = 7


class _Kept(BaseModel):
    """Stored: never rename a field, nor a value of its enums."""

    model_config = ConfigDict(frozen=True)


class OfferedMove(_Kept):
    """`was`: None for time it doesn't have yet. `now`: None when a part of it isn't needed any more."""

    block_id: UUID | None
    item_id: UUID
    title: str
    was: When | None
    now: When | None
    # The key of the conflict that `was` has
    conflict: str | None = None


class WhyOffered(StrEnum):
    # Something in your calendar is there now
    CONFLICT = "conflict"
    # It is planned after its due date
    LATE = "late"
    # It is wanted now, and fits only if something moves
    ROOM = "room"
    # It has no time yet
    PLACE = "place"


class Offer(_Kept):
    kind: Literal["moves"] = "moves"
    why: WhyOffered
    # The task it is about; None: several
    item_id: UUID | None = None
    due: date | None = None
    # The length you gave the task
    minutes: int | None = None
    moves: tuple[OfferedMove, ...] = ()
    # In free time, against none of your rules
    within_rules: bool = False
    # On something else, with no other time this week
    stuck: tuple[OfferedMove, ...] = ()
    # The firm rule of yours its times break, this once
    rule_id: UUID | None = None

    @property
    def conflicts(self) -> tuple[str, ...]:
        """Those it is about, by their keys."""
        return tuple(sorted(each.conflict for each in (*self.moves, *self.stuck) if each.conflict is not None))


class FreeDay(_Kept):
    day: date
    # Free within its hours
    minutes: int
    away: bool


class After(_Kept):
    title: str
    starts_at: datetime | None


class NoPlace(_Kept):
    """A task that would miss its due date."""

    kind: Literal["no_fit"] = "no_fit"
    item_id: UUID
    title: str
    due: date
    due_at: datetime
    minutes: int
    after: tuple[After, ...] = ()
    days: tuple[FreeDay, ...] = ()
    ways: tuple[WayOutKind, ...]
    # The one firm rule to break for it to fit, and when it would be
    rule_id: UUID | None = None
    at: When | None = None


type About = Annotated[Offer | NoPlace, Field(discriminator="kind")]
ABOUT: TypeAdapter[Offer | NoPlace] = TypeAdapter(About)


def when(span: spans.Span | TaskBlock) -> When:
    return When(starts_at=span.starts_at, ends_at=span.ends_at)


def all_blocks(gathered: Gathered, less: Collection[UUID] = ()) -> list[TaskBlock]:
    return [task_block(each) for each in (*gathered.movable, *gathered.staying) if each.id not in less]


def due_soon(gathered: Gathered, item_id: UUID) -> datetime | None:
    """When it is due, if that is still to come in the weeks planned."""
    wanted = gathered.wanted.get(item_id)
    if wanted is None or wanted.due_at is None or wanted.due is None:
        return None
    return wanted.due_at if gathered.week.now < wanted.due_at <= gathered.horizon.ends_at else None


def added(gathered: Gathered, item_id: UUID, places: Places) -> tuple[OfferedMove, ...]:
    title = gathered.titles[item_id]
    return tuple(OfferedMove(block_id=None, item_id=item_id, title=title, was=None, now=when(each)) for each in places)


def moved(gathered: Gathered, block: BlockNow, to: spans.Span | None) -> OfferedMove:
    there = {"block_id": block.id, "item_id": block.item_id, "title": gathered.titles[block.item_id]}
    return OfferedMove(**there, was=when(task_block(block)), now=when(to) if to else None)


def of_changes(gathered: Gathered, changes: Changes) -> tuple[OfferedMove, ...]:
    """What moves first, then what is new."""
    found = [moved(gathered, old, spans.Span(to.starts_at, to.ends_at)) for old, to, _ in changes.moved]
    found += [moved(gathered, each, None) for each in changes.removed]
    for to, _ in changes.added:
        found += added(gathered, to.item_id, (spans.Span(to.starts_at, to.ends_at),))
    return tuple(found)


def for_conflicts(gathered: Gathered, conflicts: Sequence[Conflict]) -> Offer | None:
    """One offer for them all: the next free time of each, clear of the others."""
    others = all_blocks(gathered, {each.block.id for each in conflicts})
    moves, stuck = [], []
    for each in conflicts:
        places = place_block(gathered, each.block, others)
        others.append(task_block(each.block))
        if places:
            others[-1] = others[-1].model_copy(update=dict(when(places[0])))
        offered = moved(gathered, each.block, places[0] if places else None)
        (moves if places else stuck).append(offered.model_copy(update={"conflict": each.key}))
    if not conflicts:
        return None
    return Offer(why=WhyOffered.CONFLICT, item_id=one_item((*moves, *stuck)), moves=tuple(moves), stuck=tuple(stuck))


def one_item(moves: Sequence[OfferedMove]) -> UUID | None:
    return moves[0].item_id if len({each.item_id for each in moves}) == 1 else None


def still_good(gathered: Gathered, about: Offer | NoPlace) -> bool:
    """Whether every block is where the offer found it, and every time it offers is still free."""
    if isinstance(about, NoPlace):
        return about.at is None or is_free(gathered, spans.Span(about.at.starts_at, about.at.ends_at))
    here = {each.id: when(task_block(each)) for each in (*gathered.movable, *gathered.staying) if each.starts_at}
    every = (*about.moves, *about.stuck)
    ids = {each.block_id for each in every if each.block_id is not None}
    return all(each.block_id is None or here.get(each.block_id) == each.was for each in every) and all(
        is_free(gathered, spans.Span(each.now.starts_at, each.now.ends_at), ids) for each in about.moves if each.now
    )


def is_pressing(gathered: Gathered, item_id: UUID) -> bool:
    """Urgent, by its priority or its due date: worth a card when it doesn't fit by itself."""
    return gathered.wanted[item_id].priority is Priority.URGENT or due_soon(gathered, item_id) is not None


def for_task(gathered: Gathered, item_id: UUID) -> Offer | NoPlace | None:
    """
    A task with no time yet: free time within your rules.

    For one that is pressing, also what would move for it, or else, when it is due, that it doesn't fit.
    """
    if not left_to_plan(gathered, item_id):
        return None
    others = all_blocks(gathered)
    if places := place_task(gathered, item_id, others, Hold.ALL)[0]:
        return _to_place(gathered, item_id, places).model_copy(update={"within_rules": True})
    if not is_pressing(gathered, item_id):
        return None
    if changes := make_room(gathered, item_id):
        return about_task(gathered, item_id, WhyOffered.ROOM, of_changes(gathered, changes))
    return _against_a_rule(gathered, item_id, others)


def about_task(gathered: Gathered, item_id: UUID, why: WhyOffered, moves: tuple[OfferedMove, ...] = ()) -> Offer:
    wanted = gathered.wanted[item_id]
    return Offer(why=why, item_id=item_id, due=wanted.due, minutes=wanted.estimate, moves=moves)


def _to_place(gathered: Gathered, item_id: UUID, places: Places) -> Offer:
    return about_task(gathered, item_id, WhyOffered.PLACE, added(gathered, item_id, places))


def _against_a_rule(gathered: Gathered, item_id: UUID, others: list[TaskBlock]) -> Offer | NoPlace | None:
    """A time that only a "when possible" rule is against; else, for one that is due, the ways out there are."""
    places, plan = place_task(gathered, item_id, others, Hold.NONE)
    if places:
        return _to_place(gathered, item_id, places)
    if due_soon(gathered, item_id) is None:
        return None
    out = plan.not_placed[0] if plan and plan.not_placed else None
    return no_place(gathered, item_id, left_to_plan(gathered, item_id), out, others)


def from_result(gathered: Gathered, out: DidNotFit, blocks: Sequence[TaskBlock]) -> NoPlace | None:
    """Of what a replan left out, only what would miss its due date (D86)."""
    if out.minutes is None or due_soon(gathered, out.item_id) is None:
        return None
    way = out.exception
    at = lasting(way.starts_at, out.minutes) if way else None
    return _no_place(gathered, out.item_id, out.minutes, blocks, (way.rule_id, at) if way and at else None)


def no_place(
    gathered: Gathered, item_id: UUID, minutes: int, out: NotPlaced | None, blocks: Sequence[TaskBlock]
) -> NoPlace:
    way = out.way_out if out else None
    exception = (gathered.origins[way.rule_id], lasting(way.starts_at, minutes)) if way else None
    return _no_place(gathered, item_id, minutes, blocks, exception)


def lasting(starts_at: datetime, minutes: int) -> When:
    return When(starts_at=starts_at, ends_at=starts_at + timedelta(minutes=minutes))


def _no_place(
    gathered: Gathered, item_id: UUID, minutes: int, blocks: Sequence[TaskBlock], exception: tuple[UUID, When] | None
) -> NoPlace:
    wanted, due_at = gathered.wanted[item_id], due_soon(gathered, item_id)
    assert wanted.due is not None  # noqa: S101 - what `due_soon` asks for
    assert due_at is not None  # noqa: S101 - whoever calls asked
    starts = {each.task_id: each.starts_at for each in sorted(blocks, key=lambda b: b.starts_at, reverse=True)}
    ways = [WayOutKind.ALLOW_EXCEPTION] if exception else []
    ways += [WayOutKind.NEXT_WEEK, *([] if wanted.has_tasks else [WayOutKind.DROP])]
    return NoPlace(
        item_id=item_id,
        title=wanted.title,
        due=wanted.due,
        due_at=due_at,
        minutes=minutes,
        after=tuple(
            After(title=gathered.wanted[each].title, starts_at=starts.get(each))
            for each in sorted(wanted.waits_for)
            if each in gathered.wanted
        ),
        days=_free_days(gathered, item_id, blocks, due_at),
        ways=tuple(ways),
        rule_id=exception[0] if exception else None,
        at=exception[1] if exception else None,
    )


def _free_days(gathered: Gathered, item_id: UUID, blocks: Sequence[TaskBlock], due_at: datetime) -> tuple[FreeDay, ...]:
    """What each day until its due date has left within its hours."""
    week, zone = gathered.week, gathered.horizon.zone
    task = next(each for each in week.tasks if each.id == item_id)
    free = tuple(spans.Span(each.starts_at, each.ends_at) for each in task.allowed)
    for rule in week.rules:
        if isinstance(rule, Within) and (rule.tasks is None or item_id in rule.tasks):
            free = spans.meeting(free, spans.merged(spans.Span(each.starts_at, each.ends_at) for each in rule.spans))
    taken = (*week.busy, *blocks, *trips_beside(gathered, blocks))
    free = spans.without(free, spans.merged(spans.Span(each.starts_at, each.ends_at) for each in taken))
    away = [spans.Span(each.starts_at, each.ends_at) for each in gathered.events if not each.is_meeting]
    found = []
    for day in list(spans.days_of(spans.Span(week.now, due_at - timedelta(microseconds=1)), zone))[:_MOST_DAYS]:
        whole = (spans.Span(comes_at(day, None, zone), comes_at(day + _DAY, None, zone)),)
        left = spans.meeting(spans.meeting(free, whole), (spans.Span(week.now, due_at),))
        minutes = sum(int((each.ends_at - each.starts_at).total_seconds()) // 60 for each in left)
        found.append(FreeDay(day=day, minutes=minutes, away=bool(spans.meeting(spans.merged(away), whole))))
    return tuple(found)
