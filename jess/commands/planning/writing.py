"""
The plan as changes: which blocks move, which are new and which go, and the one command that writes them (D79, D84).

A block of a task that has another time in the new plan moves there, with its event; so an event keeps its id.
"""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import zip_longest
from typing import Any, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import delete, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.writes import EventWrite, WritableCalendar
from jess.commands.items.common import OPEN_STATUSES
from jess.commands.layer import Command, CommandError, Done
from jess.commands.planning.blocks import BlockNow, Placing, delete_events, place_events
from jess.commands.planning.examples import DAY, HOUR, example_blocks
from jess.commands.planning.gathering import Gathered
from jess.commands.planning.settled import settle
from jess.db.item_models import Item
from jess.db.planning_models import KeptDay, PlanException, PlannedBlock
from jess.db.user import require_user
from jess.solver import Plan
from jess.solver.types import Block, Why


class PlanOutdatedError(CommandError):
    """Something the plan was made from changed while it was written: nothing of it stays."""

    code = "plan_outdated"

    def __init__(self) -> None:
        super().__init__("Something changed while I was planning")


class _Times(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    starts_at: AwareDatetime
    ends_at: AwareDatetime


class AddedBlock(_Times):
    block_id: UUID
    item_id: UUID
    calendar_id: str
    event_id: str


class MovedBlock(_Times):
    block_id: UUID
    was: _Times
    calendar_id: str
    event_id: str
    # You had pinned it: it moves on your yes alone, and stays pinned
    pinned: bool = False


class RemovedBlock(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    block_id: UUID
    was: _Times


class AllowedException(BaseModel):
    """Your yes to an exception, kept so that a later replan leaves the task there."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    item_id: UUID
    rule_id: UUID
    until: AwareDatetime


class WritePlan(Command[None]):
    """
    A plan: its blocks added, moved and removed, and which due dates are at risk, in one change set.

    It goes with the write of their events (`jess.commands.calendars.writing`). Refused when a block isn't where the
    plan found it, or a task was finished or dropped meanwhile. It never touches a block you pinned, but on your yes to that
    move. `said` is its line in Activity, for what is planned between two replans.
    """

    command = "plan.write"
    run_id: UUID | None = None
    said: str | None = None
    added: tuple[AddedBlock, ...] = ()
    moved: tuple[MovedBlock, ...] = ()
    removed: tuple[RemovedBlock, ...] = ()
    at_risk: dict[UUID, bool] = Field(default_factory=dict)
    exception: AllowedException | None = None
    # A day you keep to your limit: later replans do too
    keep_day: date | None = None

    async def apply(self, session: AsyncSession) -> Done[None]:
        from jess.commands.planning.cards import follow_blocks  # noqa: PLC0415 - what a card offers is written here

        await self._check_items(session)
        user_id = await require_user(session)
        for each in self.removed:
            gone = delete(PlannedBlock).where(*_as_found(each.block_id, each.was))
            _found((await session.execute(gone.returning(PlannedBlock.id))).first())
        for each in self.moved:
            moved = (
                update(PlannedBlock)
                .where(*_as_found(each.block_id, each.was, pinned=each.pinned))
                .values(**self._values(each))
            )
            _found((await session.execute(moved.returning(PlannedBlock.id))).first())
        if self.added:
            shared = {"user_id": user_id, "kind": "work"}
            rows = [{"id": e.block_id, "item_id": e.item_id} | shared | self._values(e) for e in self.added]
            await session.execute(insert(PlannedBlock), rows)
        beside = self.run_id is None or self.exception is not None
        await follow_blocks(session, late=beside)
        if beside:
            # A replan says itself what still doesn't fit (`cards.follow_replan`)
            await settle(session, {each.item_id for each in self.added})
        for item_id, flag in self.at_risk.items():
            await session.execute(update(Item).where(Item.id == item_id).values(due_at_risk=flag))
        if self.exception is not None:
            ids = {"id": uuid.uuid7(), "user_id": user_id}
            await session.execute(insert(PlanException).values(**ids, **self.exception.model_dump()))
        if self.keep_day is not None:
            kept = pg_insert(KeptDay).values(id=uuid.uuid7(), user_id=user_id, day=self.keep_day)
            await session.execute(kept.on_conflict_do_nothing())
        return Done(self._summary(), None)

    def _values(self, block: AddedBlock | MovedBlock) -> dict[str, Any]:
        event = {"google_calendar_id": block.calendar_id, "google_event_id": block.event_id}
        return {"starts_at": block.starts_at, "ends_at": block.ends_at, "solver_run_id": self.run_id} | event

    async def _check_items(self, session: AsyncSession) -> None:
        """Locked until the end: a task that is finished right after finds its new blocks, and frees them."""
        moved = select(PlannedBlock.item_id).where(PlannedBlock.id.in_([each.block_id for each in self.moved]))
        ids = {*(each.item_id for each in self.added), *(await session.execute(moved)).scalars()}
        query = select(Item.id).where(Item.id.in_(ids), Item.status.in_(OPEN_STATUSES)).order_by(Item.id)
        if len((await session.execute(query.with_for_update(read=True))).all()) != len(ids):
            raise PlanOutdatedError

    def _summary(self) -> str:
        said = [(self.added, "added"), (self.moved, "moved"), (self.removed, "removed")]
        if self.said is not None:
            return self.said
        parts = [f"{verb} {len(each)}" for each, verb in said if each]
        if self.exception is not None:
            return "Planned a task with the exception you allowed"
        if self.keep_day is not None:
            return f"Kept {self.keep_day:%d/%m} to your limit" + (f": {', '.join(parts)}" if parts else "")
        return f"Planned your week: {', '.join(parts)}" if parts else "Checked which due dates are at risk"

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        moved, removed = await example_blocks(session)
        query = select(PlannedBlock.id, PlannedBlock.item_id).where(PlannedBlock.id.in_([moved, removed]))
        items = {row.id: row.item_id for row in await session.execute(query)}
        was, then = (_Times(starts_at=DAY + n * HOUR, ends_at=DAY + (n + 1) * HOUR) for n in range(2))
        later = {"starts_at": DAY + 5 * HOUR, "ends_at": DAY + 6 * HOUR, "calendar_id": "jess"}
        new = AddedBlock(block_id=uuid.uuid7(), item_id=items[removed], event_id="new", **later)
        return cls(
            run_id=uuid.uuid7(),
            added=(new,),
            moved=(MovedBlock(block_id=moved, was=was, event_id="moved", **later),),
            removed=(RemovedBlock(block_id=removed, was=then),),
            at_risk={items[moved]: True},
            exception=AllowedException(item_id=items[removed], rule_id=uuid.uuid7(), until=DAY + timedelta(days=7)),
            keep_day=DAY.date(),
        )


def _as_found(block_id: UUID, was: _Times, *, pinned: bool = False) -> tuple:
    row = PlannedBlock
    return row.id == block_id, row.starts_at == was.starts_at, row.ends_at == was.ends_at, row.pinned == pinned


def _found(row: object) -> None:
    if row is None:
        raise PlanOutdatedError


@dataclass(frozen=True)
class Changes:
    """From the blocks there are to those of the plan. Those that stay are left out."""

    added: tuple[tuple[Placing, Block], ...]
    moved: tuple[tuple[BlockNow, Placing, Block], ...]
    removed: tuple[BlockNow, ...]


def changes_of(gathered: Gathered, plan: Plan) -> Changes:
    now: dict[UUID, list[BlockNow]] = defaultdict(list)
    for block in gathered.movable:
        now[block.item_id].append(block)
    planned: dict[UUID, list[Block]] = defaultdict(list)
    for block in plan.blocks:
        if block.why is not Why.PINNED:
            planned[block.task_id].append(block)
    added, moved, removed = [], [], []
    for item_id in dict.fromkeys([*now, *planned]):
        before, after = _without_those_that_stay(now[item_id], planned[item_id])
        for old, new in zip_longest(before, after):
            if new is None:
                removed.append(old)
                continue
            block_id, event_id = (old.id, old.event_id) if old else (uuid.uuid7(), None)
            to = Placing(block_id, item_id, gathered.titles[item_id], new.starts_at, new.ends_at, event_id)
            if old is None:
                added.append((to, new))
            else:
                moved.append((old, to, new))
    return Changes(tuple(added), tuple(moved), tuple(removed))


def _without_those_that_stay(before: Sequence[BlockNow], after: Sequence[Block]) -> tuple[list[BlockNow], list[Block]]:
    then = {(each.starts_at, each.ends_at) for each in after}
    here = {(each.starts_at, each.ends_at) for each in before}
    gone = [each for each in before if (each.starts_at, each.ends_at) not in then]
    new = [each for each in after if (each.starts_at, each.ends_at) not in here]
    return gone, new


def times(starts_at: datetime | None, ends_at: datetime | None) -> _Times:
    assert starts_at is not None  # noqa: S101 - only blocks at times move
    assert ends_at is not None  # noqa: S101
    return _Times(starts_at=starts_at, ends_at=ends_at)


def command_for(  # noqa: PLR0913 - what a plan is, and its line
    run_id: UUID | None,
    changes: Changes,
    events: dict[UUID, tuple[str, str]],
    at_risk: dict[UUID, bool],
    exception: AllowedException | None,
    *,
    said: str | None = None,
    keep_day: date | None = None,
) -> WritePlan:
    """`events`: each block's calendar and event, once they are chosen."""

    def at(to: Placing) -> dict[str, Any]:
        calendar_id, event_id = events[to.block_id]
        ids = {"block_id": to.block_id, "calendar_id": calendar_id, "event_id": event_id}
        return ids | {"starts_at": to.starts_at, "ends_at": to.ends_at}

    return WritePlan(
        run_id=run_id,
        said=said,
        added=tuple(AddedBlock.model_validate(at(to) | {"item_id": to.item_id}) for to, _ in changes.added),
        moved=tuple(
            MovedBlock.model_validate(at(to) | {"was": times(old.starts_at, old.ends_at), "pinned": old.pinned})
            for old, to, _ in changes.moved
        ),
        removed=tuple(RemovedBlock(block_id=old.id, was=times(old.starts_at, old.ends_at)) for old in changes.removed),
        at_risk=at_risk,
        exception=exception,
        keep_day=keep_day,
    )


async def events_of(
    session: AsyncSession, calendar: WritableCalendar, changes: Changes
) -> tuple[list[EventWrite], dict[UUID, tuple[str, str]]]:
    """The writes of the changes' events, and each block's calendar and event."""
    places = [to for _, to, _ in changes.moved] + [to for to, _ in changes.added]
    writes = await place_events(session, calendar, places)
    removed = await delete_events(session, calendar, [each.event_id for each in changes.removed if each.event_id])
    events = {block_id: (calendar.external_id, write.event_id) for block_id, write in writes.items()}
    return [*removed, *writes.values()], events
