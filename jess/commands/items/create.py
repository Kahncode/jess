"""
Create an item. A preset (task, project, goal, objective, follow-up) only fills in default facets (features §3).

A follow-up is created with its wake: a condition with a deadline, written as a reminder on it (tech §3.3).
"""

import uuid
from datetime import date
from typing import Any, Self
from uuid import UUID

from pydantic import BaseModel, model_validator
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.specs import OnCondition
from jess.commands.items.common import (
    FACETS,
    Body,
    DoneKind,
    Estimate,
    ItemDroppedError,
    ItemView,
    Mode,
    OriginKind,
    Owner,
    Preset,
    Priority,
    ReviewRhythm,
    Status,
    Title,
    get_item,
    new_revision,
    view,
)
from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.spaces import CreateSpace, SpaceNotFoundError
from jess.db.models import Item, Space
from jess.db.user import require_user

# The facets each preset fills in, unless given. Behaviour reads the facets, never the preset
PRESET_DEFAULTS: dict[Preset, dict[str, Any]] = {
    Preset.TASK: {"done_kind": DoneKind.FINITE},
    Preset.PROJECT: {"done_kind": DoneKind.FINITE},
    Preset.GOAL: {"done_kind": DoneKind.ONGOING, "review_rhythm": ReviewRhythm.MONTHLY},
    Preset.OBJECTIVE: {"done_kind": DoneKind.FINITE, "review_rhythm": ReviewRhythm.QUARTERLY},
    Preset.FOLLOW_UP: {"done_kind": DoneKind.FINITE},
}


class Facets(BaseModel):
    """The facets a command sets. In a creation, None leaves the default; in a change, only those given change."""

    priority: Priority | None = None
    owner: Owner | None = None
    done_kind: DoneKind | None = None
    due: date | None = None
    estimate_min: Estimate | None = None
    mode: Mode | None = None
    place_id: UUID | None = None
    splittable: bool | None = None
    fixed: bool | None = None
    # It needs to reach the people it is with: planned only when all of them can be reached
    reach_people: bool | None = None
    time_box_start: date | None = None
    time_box_end: date | None = None
    review_rhythm: ReviewRhythm | None = None
    jess_paused: bool | None = None

    @model_validator(mode="after")
    def _time_box(self) -> Self:
        given = {"time_box_start", "time_box_end"} & self.model_fields_set
        if given and len(given) == 1:
            msg = "A time box has a start and an end, given together"
            raise ValueError(msg)
        start, end = self.time_box_start, self.time_box_end
        if (start is None) != (end is None) or (start is not None and end is not None and start > end):
            msg = "A time box starts on or before its end"
            raise ValueError(msg)
        return self

    def given_facets(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in FACETS if getattr(self, name) is not None}


class NotParentsSpaceError(CommandError):
    code = "parent_space"

    def __init__(self) -> None:
        super().__init__("An item is always in its parent's space")


class NewItem(Facets):
    """A new item in a space, or under a parent, in the parent's space."""

    title: Title
    preset: Preset = Preset.TASK
    space_id: UUID | None = None
    parent_id: UUID | None = None
    body: Body = ""
    # When it wakes: a condition with a deadline, which a follow-up has, as a reminder on it
    wake: OnCondition | None = None

    @model_validator(mode="after")
    def _placed(self) -> Self:
        if self.space_id is None and self.parent_id is None:
            msg = "An item goes in a space, or under a parent"
            raise ValueError(msg)
        if self.preset == Preset.FOLLOW_UP and self.wake is None:
            msg = "A follow-up wakes on a condition, with a deadline"
            raise ValueError(msg)
        return self


class CreateItem(Command[ItemView], NewItem):
    """A new item, with its origin, which never changes. What you create through the API is yours."""

    command = "items.create"
    origin_kind: OriginKind = OriginKind.YOU
    origin_ref: UUID | None = None
    tainted: bool = False

    async def _space(self, session: AsyncSession) -> UUID:
        if self.parent_id is not None:
            parent = await get_item(session, self.parent_id)
            if parent.status == Status.DROPPED:
                raise ItemDroppedError(parent)
            if self.space_id not in {None, parent.space_id}:
                raise NotParentsSpaceError
            return parent.space_id
        if (await session.execute(select(Space.id).where(Space.id == self.space_id))).scalar_one_or_none() is None:
            raise SpaceNotFoundError
        return self.space_id  # pyright: ignore[reportReturnType] - placed in a space when it has no parent

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        space_id, item_id = await self._space(session), uuid.uuid7()
        revision_id = uuid.uuid7() if self.body else None
        values = PRESET_DEFAULTS[self.preset] | self.given_facets()
        statement = insert(Item).values(
            id=item_id,
            user_id=await require_user(session),
            space_id=space_id,
            parent_id=self.parent_id,
            title=self.title,
            body=self.body,
            body_revision_id=revision_id,
            preset=self.preset,
            origin_kind=self.origin_kind,
            origin_ref=self.origin_ref,
            # What comes from outside content stays marked as such (features §3)
            tainted=self.tainted or self.origin_kind == OriginKind.EXTRACTED,
            **values,
        )
        await session.execute(statement)
        if revision_id is not None:
            await new_revision(session, item_id, self.body, revision_id=revision_id)
        if self.wake is not None:
            from jess.commands.reminders.rows import add_reminder  # noqa: PLC0415 - reminders read items

            await add_reminder(session, await get_item(session, item_id), self.wake)
        from jess.commands.planning.arriving import note_new  # noqa: PLC0415 - planning uses the items' commands

        await note_new(session, item_id)
        item = view(await get_item(session, item_id))
        return Done(f'Added "{self.title}"', item, space_id=space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        project = await example_item(session, "Workshop", preset=Preset.PROJECT)
        return cls(
            title="Write the outline",
            parent_id=project.id,
            body="Three parts.",
            priority=Priority.HIGH,
            due=date(2027, 1, 15),
            estimate_min=90,
            mode=Mode.DEEP,
            time_box_start=date(2027, 1, 1),
            time_box_end=date(2027, 3, 31),
        )


async def example_space(session: AsyncSession) -> UUID:
    """A new space for a command's example, named so that examples never collide."""
    return (await execute(session, CreateSpace(name=f"Example {uuid.uuid4().hex[:8]}"), actor=Actor.YOU)).value.id


async def example_item(session: AsyncSession, title: str = "Example", **fields: Any) -> ItemView:  # noqa: ANN401
    """An item for a command's example: in a new space, unless under a parent."""
    if "parent_id" not in fields and "space_id" not in fields:
        fields["space_id"] = await example_space(session)
    return (await execute(session, CreateItem(title=title, **fields), actor=Actor.YOU)).value
