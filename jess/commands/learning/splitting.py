"""
Splitting a big task (features §3): its steps, added under it at once in one change set, "Added 8 tasks", with Undo.

The model writes the steps (`split_run`, or the chat's own); this command alone adds them.
"""

from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.reading import Name
from jess.commands.items.common import (
    OPEN_STATUSES,
    Body,
    Estimate,
    Mode,
    OriginKind,
    Preset,
    QuotesItemError,
    get_item,
    lock_tree,
    quoted,
)
from jess.commands.items.create import CreateItem, example_item
from jess.commands.items.links import Link, LinkKind
from jess.commands.layer import Command, Done
from jess.db.models import Item, Series


class Step(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    title: Name
    notes: Body = ""
    estimate_min: Estimate
    mode: Mode | None = None
    # The steps that must be done first, by their place in the list, from 1: earlier ones only
    after: Annotated[tuple[Annotated[int, Field(ge=1)], ...], Field(max_length=20)] = ()


Steps = Annotated[tuple[Step, ...], Field(min_length=1, max_length=20)]


def in_order(steps: tuple[Step, ...]) -> str | None:
    """What is wrong with what each comes after, in words for the model."""
    for number, step in enumerate(steps, start=1):
        if any(each >= number for each in step.after):
            return f"Step {number} can only come after steps before it"
    return None


class SplitWanted(BaseModel):
    """The steps to add under a task or a project."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    item_id: UUID
    steps: Steps

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        if (wrong := in_order(self.steps)) is not None:
            raise ValueError(wrong)
        return self


class SplitView(BaseModel):
    item_id: UUID
    # Of the steps, in their order
    item_ids: list[UUID]


class NotToSplitError(QuotesItemError):
    code = "not_to_split"

    def __init__(self, item: Item) -> None:
        super().__init__(
            item, f"{quoted(item.title)} can't be split: only an open task or project, not one that repeats"
        )


async def to_split(session: AsyncSession, item_id: UUID) -> Item:
    """The item, if it can be split; refused otherwise."""
    item = await get_item(session, item_id)
    repeats = select(exists().where(Series.item_id == item_id, Series.stopped_at.is_(None)))
    fits = item.preset in {Preset.TASK, Preset.PROJECT} and item.status in OPEN_STATUSES and item.state == "active"
    if not fits or (await session.execute(repeats)).scalar_one():
        raise NotToSplitError(item)
    return item


class SplitItem(Command[SplitView], SplitWanted):
    """Add the steps. Each has the owner, the due day and the priority of what it is part of."""

    command = "items.split"
    # Whoever wrote the steps read someone else's words
    tainted: bool = False

    async def apply(self, session: AsyncSession) -> Done[SplitView]:
        await lock_tree(session)
        item, ids = await to_split(session, self.item_id), []
        for step in self.steps:
            given = {name: getattr(item, name) for name in ("owner", "due", "priority")}
            new = CreateItem(
                title=step.title,
                body=step.notes,
                parent_id=item.id,
                estimate_min=step.estimate_min,
                mode=step.mode,
                origin_kind=OriginKind.JESS_BREAKDOWN,
                origin_ref=item.id,
                tainted=self.tainted or item.tainted,
                **given,
            )
            ids.append((await new.apply(session)).value.id)
            for before in step.after:
                link = Link(kind=LinkKind.BLOCKS, from_item_id=ids[before - 1], to_item_id=ids[-1])
                await link.apply(session)
        added = "1 task" if len(ids) == 1 else f"{len(ids)} tasks"
        view = SplitView(item_id=item.id, item_ids=ids)
        return Done(f"Added {added} to {quoted(item.title)}", view, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, "Prepare the workshop")
        steps = (
            Step(title="Write the outline", estimate_min=60, mode=Mode.DEEP),
            Step(title="Make the slides", notes="Ten at most.", estimate_min=120, after=(1,)),
        )
        return cls(item_id=item.id, steps=steps)
