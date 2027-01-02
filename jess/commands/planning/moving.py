"""A block you move in Jess: it stays there through every replan (D84), with its event. Unpinned, it may move again."""

from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import AwareDatetime, model_validator
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.commands import BlockNotFoundError
from jess.commands.calendars.jess_calendar import jess_calendar
from jess.commands.calendars.writing import hold_syncs, write_events
from jess.commands.items.common import quoted
from jess.commands.layer import Actor, Command, CommandError, Done, Executed, execute
from jess.commands.pace.changes import note_change
from jess.commands.planning.blocks import Placing, place_events
from jess.commands.planning.cards import follow_blocks
from jess.commands.planning.examples import DAY, HOUR, example_blocks
from jess.commands.planning.passed import keep_moved_on
from jess.commands.secrets.client import SecretsClient
from jess.db.item_models import Item
from jess.db.planning_models import PlannedBlock


class NoJessCalendarError(CommandError):
    code = "no_jess_calendar"

    def __init__(self) -> None:
        super().__init__("The Jess calendar isn't there, so the block's event can't follow")


class MoveBlock(Command[None]):
    """A block at another time, pinned there. It goes with the write of its event. Nothing is planned again."""

    command = "blocks.move"
    block_id: UUID
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    # Its event, when it has one
    calendar_id: str | None = None
    event_id: str | None = None

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        if self.starts_at >= self.ends_at:
            msg = "A block ends after it starts"
            raise ValueError(msg)
        return self

    async def apply(self, session: AsyncSession) -> Done[None]:
        item = await _item_of(session, self.block_id)
        await keep_moved_on(session, self.block_id, self.starts_at)
        await note_change(session, self.block_id, self.starts_at, self.ends_at)
        values = {"starts_at": self.starts_at, "ends_at": self.ends_at, "on_date": None, "pinned": True}
        values |= {"google_calendar_id": self.calendar_id, "google_event_id": self.event_id}
        await session.execute(update(PlannedBlock).where(PlannedBlock.id == self.block_id).values(**values))
        await follow_blocks(session)
        return Done(f"Moved a block of {quoted(item.title)}", None, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        block_id, _ = await example_blocks(session)
        return cls(block_id=block_id, starts_at=DAY + 3 * HOUR, ends_at=DAY + 5 * HOUR)


class UnpinBlock(Command[None]):
    """A block the next replan may move again."""

    command = "blocks.unpin"
    block_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        item = await _item_of(session, self.block_id)
        pinned = PlannedBlock.id == self.block_id, PlannedBlock.pinned
        await session.execute(update(PlannedBlock).where(*pinned).values(pinned=False))
        return Done(f"Unpinned a block of {quoted(item.title)}", None, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        block_id, _ = await example_blocks(session, pinned=True)
        return cls(block_id=block_id)


async def _item_of(session: AsyncSession, block_id: UUID) -> Item:
    query = select(Item).join(PlannedBlock, PlannedBlock.item_id == Item.id).where(PlannedBlock.id == block_id)
    if (item := (await session.execute(query)).scalar_one_or_none()) is None:
        raise BlockNotFoundError
    return item


async def move_block(  # noqa: PLR0913 - the block and its times
    session: AsyncSession,
    client: SecretsClient,
    block_id: UUID,
    starts_at: datetime,
    ends_at: datetime,
    *,
    now: datetime,
    actor: Actor = Actor.YOU,
) -> Executed[None]:
    """Move it, its event first. Refused with nothing changed when the event can't be written, or changed since."""
    # An event has whole seconds
    starts_at, ends_at = starts_at.replace(microsecond=0), ends_at.replace(microsecond=0)
    if (calendar := await jess_calendar(session)) is not None:
        await hold_syncs(session, {calendar.account_id})
    query = select(PlannedBlock).where(PlannedBlock.id == block_id).with_for_update()
    block = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
    if block is None:
        raise BlockNotFoundError
    there = (block.starts_at, block.ends_at) == (starts_at, ends_at)
    if block.google_event_id is None or there:
        event = {"calendar_id": block.google_calendar_id, "event_id": block.google_event_id}
        command = MoveBlock(block_id=block_id, starts_at=starts_at, ends_at=ends_at, **event)
        return await execute(session, command, actor=actor)
    if calendar is None:
        raise NoJessCalendarError
    title = (await _item_of(session, block_id)).title
    place = Placing(block_id, block.item_id, title, starts_at, ends_at, block.google_event_id)
    write = (await place_events(session, calendar, [place]))[block_id]
    event = {"calendar_id": calendar.external_id, "event_id": write.event_id}
    command = MoveBlock(block_id=block_id, starts_at=starts_at, ends_at=ends_at, **event)
    return await write_events(session, client, [write], command, actor=actor, now=now)
