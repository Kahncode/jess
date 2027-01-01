"""What keeps Jess from working on a task now (features §9, tech §1.8). It starts, or goes on, once nothing does."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.costs.ledger import Purpose, limit_reached, room_left
from jess.commands.items.at_work import at_work
from jess.commands.items.common import OPEN_STATUSES, OriginKind, Status
from jess.commands.items.next_step import Tree, read_tree
from jess.commands.models.roles import Role
from jess.commands.pauses import pause_covers
from jess.commands.series import clock
from jess.commands.series.views import OccurrenceView, current_occurrences
from jess.db.item_work_models import ItemWork
from jess.db.models import Condition, Item, Reminder, Series, Space

# A refused call may have met what others under way had reserved: it is tried again then, whatever the room
_TRY_AGAIN = timedelta(days=1)


class HeldBy(StrEnum):
    PAUSED = "paused"
    SPACE_PAUSED = "space_paused"
    # Added from outside, and not kept by the user yet
    NOT_KEPT = "not_kept"
    SET_ASIDE = "set_aside"
    # On someone, on a condition, or for its next time
    WAITING = "waiting"
    BLOCKED = "blocked"
    # What is under it is open
    STEPS = "steps"
    # Another agent of the user's is on it
    AGENT = "agent"
    # A spending limit
    LIMIT = "limit"


def purpose_of(item_id: UUID) -> Purpose:
    return Purpose(Role.CHAT, item_id=item_id)


@dataclass(frozen=True)
class Known:
    """What some tasks are in, and what holds each, as read at once."""

    tree: Tree
    _paused_spaces: frozenset[UUID]
    _repeating: frozenset[UUID]
    _occurrences: Mapping[UUID, OccurrenceView]
    _on_conditions: frozenset[UUID]
    _of_agents: frozenset[UUID]
    # The steps Jess left for you
    _left: frozenset[UUID]

    def occurrence(self, item_id: UUID) -> UUID | None:
        """Of a repeating task, the time to work for, once it has come."""
        now = self._occurrences.get(item_id)
        return None if now is None or now.due_at > clock.now() else now.id

    def next_occurrence(self, item_id: UUID) -> UUID | None:
        """Of a repeating task, the time that is open, come or not."""
        now = self._occurrences.get(item_id)
        return None if now is None else now.id

    def repeats(self, item_id: UUID) -> bool:
        return item_id in self._repeating

    def _has_steps(self, item_id: UUID, *, prepares: bool) -> bool:
        """What is open under it. The steps Jess left for you are of its last work, so they hold no other."""
        rows = (self.tree.rows[each] for each in self.tree.under[item_id] if not prepares or each not in self._left)
        return any(row.status in OPEN_STATUSES for row in rows)

    def held_by(self, item_id: UUID, *, off_schedule: bool = False, prepares: bool = False) -> HeldBy | None:
        """
        All but the spending limits, which change with each call.

        `off_schedule`: it waits for none of its times. `prepares`: the task is yours.
        """
        line = [self.tree.rows[each] for each in self.tree.line(item_id)]
        statuses = {row.status for row in line}
        comes_later = not off_schedule and self.repeats(item_id) and self.occurrence(item_id) is None
        found = {
            HeldBy.PAUSED: any(row.jess_paused for row in line),
            HeldBy.SPACE_PAUSED: line[0].space_id in self._paused_spaces,
            HeldBy.NOT_KEPT: any(row.state != "active" for row in line),
            HeldBy.SET_ASIDE: Status.PAUSED in statuses,
            HeldBy.WAITING: Status.WAITING in statuses or comes_later or item_id in self._on_conditions,
            HeldBy.BLOCKED: self.tree.is_held(item_id),
            HeldBy.STEPS: self._has_steps(item_id, prepares=prepares),
            HeldBy.AGENT: item_id in self._of_agents,
        }
        return next((by for by, holds in found.items() if holds), None)


async def read_known(session: AsyncSession, item_ids: Collection[UUID]) -> Known:
    ids = list(item_ids)
    paused = select(Space.id).where(pause_covers(Space.paused, Space.paused_until, clock.now()))
    repeating = select(Series.item_id).where(Series.item_id.in_(ids), Series.stopped_at.is_(None))
    conditions = select(Reminder.item_id).join(Condition, Condition.id == Reminder.condition_id)
    conditions = conditions.where(Reminder.item_id.in_(ids), Condition.fired_at.is_(None))
    left = select(Item.id).where(Item.parent_id.in_(ids), Item.origin_kind == OriginKind.JESS_LEFT)
    return Known(
        await read_tree(session, ids),
        frozenset(await session.scalars(paused)),
        frozenset(await session.scalars(repeating)),
        await current_occurrences(session, ids),
        frozenset(await session.scalars(conditions)),
        frozenset(await at_work(session, ids)),
        frozenset(await session.scalars(left)),
    )


async def at_limit(session: AsyncSession, work: ItemWork) -> bool:
    """Whether a limit it counts against is used up, or stopped it and has no more room since."""
    purpose = purpose_of(work.item_id)
    if await limit_reached(session, purpose) is not None:
        return True
    if work.limited_at is None or work.limit_room is None or work.limited_at + _TRY_AGAIN <= clock.now():
        return False
    return await room_left(session, purpose) <= work.limit_room


async def held_by(session: AsyncSession, work: ItemWork) -> HeldBy | None:
    known = await read_known(session, [work.item_id])
    if work.item_id not in known.tree.rows:
        return None
    by = known.held_by(work.item_id, off_schedule=work.off_schedule, prepares=work.prepares)
    return by or (HeldBy.LIMIT if await at_limit(session, work) else None)


async def may_go_on(session: AsyncSession, work: ItemWork) -> bool:
    """Whether what it waited for may start it again. What is open under it by then is a part of its work."""
    return await held_by(session, work) in {None, HeldBy.STEPS}
