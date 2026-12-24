"""What a rule applies to: a space, an item with everything under it, a mode of work, or everything."""

from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import ItemDroppedError, Mode, Status, get_item
from jess.commands.scheduling.hours import refuse
from jess.commands.spaces import SpaceNotFoundError
from jess.db.models import Space
from jess.db.scheduling_models import SchedulingRule


class Scope(BaseModel):
    """At most one of the three: everything when none is given."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    space_id: UUID | None = None
    # A project, or any other item: it applies to the items under it too
    item_id: UUID | None = None
    mode: Mode | None = None

    @model_validator(mode="after")
    def _one_at_most(self) -> Self:
        if sum(value is not None for value in (self.space_id, self.item_id, self.mode)) > 1:
            refuse("one_scope", "A rule applies to a space, an item or a mode, one of them")
        return self

    def matches(self) -> ColumnElement[bool]:
        """The rules on exactly this."""
        return (
            SchedulingRule.space_id.is_not_distinct_from(self.space_id)
            & SchedulingRule.item_id.is_not_distinct_from(self.item_id)
            & SchedulingRule.mode.is_not_distinct_from(self.mode)
        )


class ScopeView(BaseModel):
    """The same, with the space's name or the item's title. A mode and everything have none."""

    space_id: UUID | None = None
    item_id: UUID | None = None
    mode: Mode | None = None
    name: str | None = None

    def words(self) -> str:
        if self.mode is not None:
            return f' for the mode "{self.mode}"'
        return f' for "{self.name}"' if self.name is not None else ""


async def named(session: AsyncSession, scope: Scope) -> tuple[ScopeView, UUID | None]:
    """The scope with its name, and its space for Activity. Refused when it is gone, or a dropped item."""
    name, space_id = None, scope.space_id
    if scope.space_id is not None:
        query = select(Space.name).where(Space.id == scope.space_id).with_for_update(read=True, key_share=True)
        if (name := (await session.execute(query)).scalar_one_or_none()) is None:
            raise SpaceNotFoundError
    if scope.item_id is not None:
        item = await get_item(session, scope.item_id, lock=True)
        if item.status == Status.DROPPED:
            raise ItemDroppedError(item.title)
        name, space_id = item.title, item.space_id
    return ScopeView(**scope.model_dump(), name=name), space_id


async def space_of(session: AsyncSession, scope: ScopeView) -> UUID | None:
    """The space a rule there is belongs to, for Activity."""
    return (await get_item(session, scope.item_id)).space_id if scope.item_id else scope.space_id
