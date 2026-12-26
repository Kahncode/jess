"""
Usual lengths (tech §3.8): how long a kind of work takes in a project, from the tasks already done.

The median of the lengths they had when they were finished, which you may have corrected. What planned blocks and their
changes say comes in M16.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from statistics import median
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Mode, Preset, Status
from jess.commands.items.projects import projects_above
from jess.db.models import Item

# With fewer done, the model's own estimate stands
_ENOUGH = 3
# Of one kind and project: how you work now, not years ago
_LATEST = 20


@dataclass(frozen=True)
class UsualLengths:
    """In minutes, by mode and nearest project; None: in no project."""

    by_kind: dict[tuple[Mode, UUID | None], int] = field(default_factory=dict)

    def of(self, mode: Mode | None, project_id: UUID | None) -> int | None:
        return None if mode is None else self.by_kind.get((mode, project_id))


async def usual_lengths(session: AsyncSession) -> UsualLengths:
    done = select(Item.mode, Item.parent_id, Item.estimate_min).where(
        Item.status == Status.DONE,
        Item.preset == Preset.TASK,
        Item.mode.is_not(None),
        Item.estimate_min.is_not(None),
    )
    projects: dict[UUID | None, UUID | None] = {}
    found: dict[tuple[Mode, UUID | None], list[int]] = defaultdict(list)
    for mode, parent_id, minutes in (await session.execute(done.order_by(Item.done_at.desc(), Item.id))).all():
        if parent_id not in projects:
            projects[parent_id] = await nearest_project(session, parent_id)
        lengths = found[Mode(mode), projects[parent_id]]
        if minutes is not None and len(lengths) < _LATEST:
            lengths.append(minutes)
    return UsualLengths({kind: round(median(each)) for kind, each in found.items() if len(each) >= _ENOUGH})


async def nearest_project(session: AsyncSession, item_id: UUID | None) -> UUID | None:
    """The item itself when it is a project, or the first one above it."""
    return next((each for each, _ in await projects_above(session, item_id)), None)
