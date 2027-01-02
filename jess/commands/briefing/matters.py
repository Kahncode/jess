"""
What matters most, and what is coming up (features §10): picked and ordered by code, the same on each read.

What would miss its due date first, then the week's objectives, then by priority. A thing is one line, whatever is under
it: of a project and its task, whichever comes first. None waits, comes after something, or has nothing to do next.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import starts
from jess.commands.injection.origins import outside_items
from jess.commands.items.common import OPEN_STATUSES, Owner, Priority, Status
from jess.commands.items.next_step import Step, Tree, read_tree
from jess.commands.objectives.weeks import in_formats, same_week
from jess.commands.pauses import is_paused
from jess.commands.routines.kinds import NoSettings, PartKind, PartRow, RowLink, register_part
from jess.commands.time_off.away import off_now
from jess.commands.zones import zone_or_utc
from jess.db.item_models import Item
from jess.db.models import Space, WeekObjective
from jess.db.planning_models import PlannedBlock

MOST = 3
_MOST_COMING = 5
# Further out, the last replan said whether it still fits (`items.due_at_risk`)
_NEXT_DAYS = timedelta(days=7)
_PRIORITIES = {priority.value: rank for rank, priority in enumerate(Priority)}
_READY = {Status.NOT_STARTED, Status.PLANNED, Status.IN_PROGRESS}


@dataclass(frozen=True)
class _Planned:
    starts_at: datetime | None
    ends_at: datetime | None
    on_date: date | None


@dataclass
class _Now:
    """Everything it is picked from."""

    now: datetime
    today: date
    zone: ZoneInfo
    tree: Tree
    objectives: set[UUID]
    # Flagged by the last replan
    at_risk: set[UUID]
    # Paused, or off
    held_spaces: set[UUID]
    # The time to come of each
    planned: dict[UUID, list[_Planned]]

    @classmethod
    async def read(cls, session: AsyncSession, now: datetime) -> _Now:
        zone = await zone_or_utc(session)
        today = now.astimezone(zone).date()
        # The week today is in the middle of, so the one it is in
        week = await in_formats(session, today - timedelta(days=3))
        chosen = select(WeekObjective.item_id).where(same_week(week))
        flagged = select(Item.id).where(Item.due_at_risk, Item.status.in_(OPEN_STATUSES))
        spaces = (await session.execute(select(Space))).scalars()
        block, planned = PlannedBlock, defaultdict[UUID, list[_Planned]](list)
        to_come = select(block.item_id, block.starts_at, block.ends_at, block.on_date).where(
            (block.ends_at > now) | (block.on_date >= today)
        )
        for item_id, starts_at, ends_at, on_date in await session.execute(to_come):
            planned[item_id].append(_Planned(starts_at, ends_at, on_date))
        return cls(
            now=now,
            today=today,
            zone=zone,
            tree=await read_tree(session),
            objectives=set((await session.execute(chosen)).scalars()),
            at_risk=set((await session.execute(flagged)).scalars()),
            held_spaces={each.id for each in spaces if is_paused(each.paused, each.paused_until)}
            | await off_now(session, now),
            planned=planned,
        )

    def misses(self, item_id: UUID) -> bool:
        """Whether it would miss its due date as things are planned."""
        due = self.tree.rows[item_id].due
        if due is None:
            return False
        if due < self.today or item_id in self.at_risk:
            return True
        if due >= self.today + _NEXT_DAYS:
            return False
        ends_at = starts(due + timedelta(days=1), self.zone)
        return not all(self._in_time(each, due, ends_at) for each in self._to_do(item_id))

    def _to_do(self, item_id: UUID) -> list[UUID]:
        under = [each for each in self.tree.everything_under(item_id) if self.tree.is_leaf(each)]
        return under or [item_id]

    def _in_time(self, item_id: UUID, due: date, ends_at: datetime) -> bool:
        """Whether some of its time is before that day ends."""
        return any(
            each.on_date <= due if each.on_date else each.starts_at is not None and each.starts_at < ends_at
            for each in self.planned.get(item_id, ())
        )

    def can_do(self, item_id: UUID) -> bool:
        """Yours, and something of it can be done now."""
        row, tree = self.tree.rows[item_id], self.tree
        mine = row.status in _READY and row.owner != Owner.JESS and row.space_id not in self.held_spaces
        return mine and not tree.is_held(item_id) and (tree.is_leaf(item_id) or self.step(item_id) is not None)

    def step(self, item_id: UUID) -> Step | None:
        return self.tree.step(item_id, lambda each: self.tree.rows[each].owner != Owner.JESS)

    def rank(self, item_id: UUID) -> tuple[Any, ...] | None:
        """The first is what matters most. None: nothing says that it does."""
        row = self.tree.rows[item_id]
        due, priority = row.due or date.max, _PRIORITIES.get(row.priority, len(_PRIORITIES))
        if self.misses(item_id):
            return 0, due, priority, item_id
        if item_id in self.objectives:
            return 1, priority, due, item_id
        return (2, priority, due, item_id) if row.priority or row.due else None


def _most(here: _Now, ids: Iterable[UUID]) -> list[UUID]:
    ranked = sorted((rank, each) for each in ids if (rank := here.rank(each)) is not None)
    picked: list[UUID] = []
    for _, each in ranked:
        line = set(here.tree.line(each))
        if len(picked) < MOST and not any(other in line or each in here.tree.line(other) for other in picked):
            picked.append(each)
    return picked


async def what_matters(session: AsyncSession, _: NoSettings, now: datetime) -> list[PartRow]:
    here = await _Now.read(session, now)
    picked = _most(here, [each for each in here.tree.rows if here.can_do(each)])
    steps = {each: here.step(each) for each in picked}
    outside = await outside_items(session, {*picked, *(step.id for step in steps.values() if step)})
    rows = []
    for each in picked:
        step, row = steps[each], here.tree.rows[each]
        at, on = _next_time(here, step.id if step else each)
        note = f"Next: {step.title}" if step else "Planned" if at or on else None
        rows.append(
            PartRow(
                text=row.title,
                untrusted=each in outside or (step is not None and step.id in outside),
                note=note,
                at=at,
                on=on,
                due=row.due,
                link=RowLink(to="item", id=str(each)),
            )
        )
    return rows


def _next_time(here: _Now, item_id: UUID) -> tuple[datetime | None, date | None]:
    blocks = here.planned.get(item_id, [])
    if times := [each.starts_at for each in blocks if each.starts_at]:
        return min(times), None
    return None, min((each.on_date for each in blocks if each.on_date), default=None)


async def coming_up(session: AsyncSession, _: NoSettings, now: datetime) -> list[PartRow]:
    """The due dates of the next days that would be missed, whether or not something else can be done first."""
    here = await _Now.read(session, now)
    due = [
        (row.due, item_id)
        for item_id, row in here.tree.rows.items()
        if row.status in OPEN_STATUSES and row.state == "active" and row.owner != Owner.JESS and row.due is not None
        if here.today <= row.due <= here.today + _NEXT_DAYS and row.space_id not in here.held_spaces
        if here.misses(item_id)
    ]
    found = [item_id for _, item_id in sorted(due)[:_MOST_COMING]]
    outside = await outside_items(session, found)
    return [
        PartRow(
            text=(row := here.tree.rows[each]).title,
            untrusted=each in outside,
            note="Not all of it is planned before then" if each in here.planned else "No time planned before then",
            due=row.due,
            link=RowLink(to="item", id=str(each)),
        )
        for each in found
    ]


MATTERS = register_part(
    PartKind(
        "brief.matters",
        "What matters most",
        NoSettings,
        what_matters,
        about="Three things at most, each with its next step",
    )
)
COMING = register_part(
    PartKind(
        "brief.coming",
        "Coming up",
        NoSettings,
        coming_up,
        about="Due dates of the next days that are at risk",
        only_new=True,
    )
)
