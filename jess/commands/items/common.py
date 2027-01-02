"""What the item commands share: the facets' values, the item as the API shows it, and reading items and trees."""

import hashlib
import json
import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import Select, func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.layer import CommandError, NotFoundError
from jess.db.models import BodyRevision, Item, WaitingOn
from jess.db.user import require_user


class Preset(StrEnum):
    TASK = "task"
    PROJECT = "project"
    GOAL = "goal"
    OBJECTIVE = "objective"
    # An item whose wake is a condition with a deadline (features §3): "when the room is booked, or Friday"
    FOLLOW_UP = "follow_up"


class Status(StrEnum):
    NOT_STARTED = "not_started"
    PLANNED = "planned"
    IN_PROGRESS = "in_progress"
    WAITING = "waiting"
    DONE = "done"
    PAUSED = "paused"
    DROPPED = "dropped"


# Still to do: neither done nor dropped
OPEN_STATUSES = (Status.NOT_STARTED, Status.PLANNED, Status.IN_PROGRESS, Status.WAITING, Status.PAUSED)


class Priority(StrEnum):
    URGENT = "urgent"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Owner(StrEnum):
    YOU = "you"
    JESS = "jess"
    TOGETHER = "together"


class DoneKind(StrEnum):
    FINITE = "finite"
    ONGOING = "ongoing"


class Mode(StrEnum):
    DEEP = "deep"
    QUICK = "quick"
    CALL = "call"
    EMAIL = "email"
    ERRAND = "errand"
    ADMIN = "admin"
    SOCIAL = "social"


class ReviewRhythm(StrEnum):
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    YEARLY = "yearly"


class OriginKind(StrEnum):
    YOU = "you"
    JESS_BREAKDOWN = "jess_breakdown"
    # What is left for you of something you never get to, once Jess prepared the rest
    JESS_LEFT = "jess_left"
    EXTRACTED = "extracted"
    IMPORT = "import"
    # Another agent of yours, whose key `origin_ref` is
    AGENT = "agent"


class Took(StrEnum):
    """How long a task took beside its estimate."""

    QUICKER = "quicker"
    ABOUT_RIGHT = "about_right"
    LONGER = "longer"


Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Body = Annotated[str, StringConstraints(max_length=100_000)]
# Expected effort, in minutes
Estimate = Annotated[int, Field(ge=1, le=100_000)]

# Every facet, as the columns of items
FACETS = (
    "priority",
    "owner",
    "done_kind",
    "due",
    "estimate_min",
    "mode",
    "place_id",
    "splittable",
    "fixed",
    "reach_people",
    "time_box_start",
    "time_box_end",
    "review_rhythm",
    "jess_paused",
)


class ItemFields(BaseModel):
    """An item as lists show it: every field but its body."""

    id: UUID
    space_id: UUID
    parent_id: UUID | None
    title: str
    preset: Preset
    state: str
    status: Status
    priority: Priority | None
    owner: Owner
    done_kind: DoneKind
    due: date | None
    estimate_min: int | None
    # As you said once it was done, in the evening wrap
    took: Took | None
    mode: Mode | None
    place_id: UUID | None
    splittable: bool
    fixed: bool
    # Planned only when all of its people can be reached
    reach_people: bool
    time_box_start: date | None
    time_box_end: date | None
    review_rhythm: ReviewRhythm | None
    jess_paused: bool
    # Not planned before that day: you moved it to a later week
    plan_from: date | None
    # The last replan found too little time before its due date, which is after the weeks it planned
    due_at_risk: bool
    origin_kind: OriginKind
    origin_ref: UUID | None
    tainted: bool
    done_at: datetime | None
    created_at: datetime


class ItemView(ItemFields):
    body: str
    # The revision a body save starts from: None while the body was never saved
    body_revision_id: UUID | None


class ItemRef(BaseModel):
    id: UUID
    title: str


class ItemNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such item")


class QuotesItemError(CommandError):
    """A refusal that holds words of items, their titles or notes: a run that gets it has read those items."""

    def __init__(self, item: Item | ItemRef, message: str, *others: ItemRef) -> None:
        super().__init__(message)
        self.item_ids = {item.id, *(each.id for each in others)}


class ItemDroppedError(QuotesItemError):
    code = "dropped"

    def __init__(self, item: Item) -> None:
        super().__init__(item, f"{quoted(item.title)} is dropped: bring it back first")


class ItemClosedError(QuotesItemError):
    code = "closed"

    def __init__(self, item: Item) -> None:
        super().__init__(item, f"{quoted(item.title)} is done or dropped")


def view(item: Item) -> ItemView:
    return ItemView.model_validate(item, from_attributes=True)


async def get_item(session: AsyncSession, item_id: UUID, *, lock: bool = False) -> Item:
    """The item as it is now, locked until the transaction ends with `lock`."""
    query = select(Item).where(Item.id == item_id).execution_options(populate_existing=True)
    item = (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()
    if item is None:
        raise ItemNotFoundError
    return item


async def lock_tree(session: AsyncSession) -> None:
    """
    Wait for any other transaction changing the shape of the user's items, parents or `blocks` links, to end.

    Taken before reading what a loop check needs, so two requests can't build a loop together.
    """
    await session.execute(text("SELECT jess_lock_item_tree()"))


def subtree(*roots: UUID | Select[UUID]) -> Select[UUID]:
    """The ids of the roots and of every item under them: the roots are ids, or a query of ids."""
    query = roots[0] if len(roots) == 1 and isinstance(roots[0], Select) else roots
    tree = select(Item.id).where(Item.id.in_(query)).cte("tree", recursive=True)
    child = aliased(Item)
    tree = tree.union_all(select(child.id).where(child.parent_id == tree.c.id))
    return select(tree.c.id)


async def count(session: AsyncSession, query: Select[Any]) -> int:
    return (await session.execute(select(func.count()).select_from(query.subquery()))).scalar_one()


def quoted(title: str) -> str:
    return f'"{title}"'


def words_digest(item: Item) -> str:
    """Of its title and notes: another once the task says something else."""
    return hashlib.sha256(json.dumps([item.title, item.body]).encode()).hexdigest()


def items_word(number: int) -> str:
    return f"{number} item" if number == 1 else f"{number} items"


async def new_revision(session: AsyncSession, item_id: UUID, body: str, *, revision_id: UUID | None = None) -> UUID:
    revision_id = revision_id or uuid.uuid7()
    values = {"id": revision_id, "user_id": await require_user(session), "item_id": item_id, "body": body}
    await session.execute(insert(BodyRevision).values(**values))
    return revision_id


async def close_waits(session: AsyncSession, item_ids: list[UUID]) -> None:
    """End the open waits of these items, as their status leaves waiting."""
    statement = update(WaitingOn).where(WaitingOn.item_id.in_(item_ids), WaitingOn.closed_at.is_(None))
    await session.execute(statement.values(closed_at=func.now()))
