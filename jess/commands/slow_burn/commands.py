"""
Where what you never get to is looked for, what you passed over, and what you want left alone (features §11).

None of them writes the item, so none counts as an edit of it.
"""

from typing import Any, Self
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import OPEN_STATUSES, ItemClosedError, get_item, quoted
from jess.commands.items.create import example_item, example_space
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.spaces import SpaceNotFoundError
from jess.db.models import Space
from jess.db.slow_burn_models import SlowBurn
from jess.db.user import require_user


class SlowBurnSpace(BaseModel):
    id: UUID
    name: str
    # Whether what you never get to is looked for there
    on: bool


async def list_slow_burn_spaces(session: AsyncSession) -> list[SlowBurnSpace]:
    """Every space, oldest first."""
    rows = await session.execute(select(Space.id, Space.name, Space.slow_burn).order_by(Space.created_at, Space.id))
    return [SlowBurnSpace(id=space_id, name=name, on=on) for space_id, name, on in rows]


class TurnSlowBurn(Command[SlowBurnSpace]):
    """Look for what you never get to in a space, or stop looking there."""

    command = "slow_burn.turn"
    space_id: UUID
    on: bool

    async def apply(self, session: AsyncSession) -> Done[SlowBurnSpace]:
        statement = update(Space).where(Space.id == self.space_id).values(slow_burn=self.on).returning(Space.name)
        name = (await session.execute(statement)).scalar_one_or_none()
        if name is None:
            raise SpaceNotFoundError
        does = "Bringing up" if self.on else "No longer bringing up"
        view = SlowBurnSpace(id=self.space_id, name=name, on=self.on)
        return Done(f"{does} what you never get to in {name}", view, space_id=self.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(space_id=await example_space(session), on=True)


async def _keep(session: AsyncSession, item_id: UUID, first: dict[str, Any], then: dict[str, Any]) -> None:
    new = upsert(SlowBurn).values(item_id=item_id, user_id=await require_user(session), **first)
    await session.execute(new.on_conflict_do_update(index_elements=["item_id"], set_=then))


async def start_again(session: AsyncSession, item_id: UUID) -> None:
    """In the command that keeps what you said is in the way: it was never passed over since."""
    await _keep(session, item_id, {"passed_over": 0}, {"passed_over": 0})


class PassOver(Command[None]):
    """It was brought up, and you didn't take it on: counted, for when to ask what is in the way."""

    command = "slow_burn.pass_over"
    item_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        item = await get_item(session, self.item_id)
        if item.status not in OPEN_STATUSES:
            raise ItemClosedError(item)
        await _keep(session, item.id, {"passed_over": 1}, {"passed_over": SlowBurn.passed_over + 1})
        return Done(f"Passed over {quoted(item.title)}", None, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        example = cls(item_id=(await example_item(session, "Fix the garden gate")).id)
        await execute(session, example, actor=Actor.YOU)
        return example


class LeaveAlone(Command[None]):
    """Never bring it up again, nor anything in it, until you take that back."""

    command = "slow_burn.leave_alone"
    item_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        item = await get_item(session, self.item_id)
        await _keep(session, item.id, {"left_alone": True}, {"left_alone": True})
        return Done(f"Leaving {quoted(item.title)} alone", None, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(item_id=(await PassOver.example(session)).item_id)


class BringUpAgain(Command[None]):
    """Take "Leave it alone" back. How often it was passed over starts again too."""

    command = "slow_burn.bring_up_again"
    item_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        item = await get_item(session, self.item_id)
        await session.execute(delete(SlowBurn).where(SlowBurn.item_id == item.id, SlowBurn.left_alone))
        return Done(f"{quoted(item.title)} may be brought up again", None, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        left = await LeaveAlone.example(session)
        await execute(session, left, actor=Actor.YOU)
        return cls(item_id=left.item_id)
