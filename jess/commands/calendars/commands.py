"""The commands that record what Jess writes in your calendars: which calendar is its own, and each block's event."""

import uuid
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Command, Done, NotFoundError
from jess.db.calendar_write_models import JessCalendarRow
from jess.db.planning_models import PlannedBlock
from jess.db.user import require_user
from shared.sign_in_contract import AccountId, Provider


class BlockNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such planned block")


class KeepJessCalendar(Command[None]):
    """Which calendar is the Jess calendar, in the place of another. Kept when its account is removed."""

    command = "calendars.keep_jess_calendar"
    provider: Provider
    account_id: AccountId
    external_id: Annotated[str, Field(min_length=1, max_length=1024)]

    async def apply(self, session: AsyncSession) -> Done[None]:
        values = {**self.model_dump(), "moving_to": None}
        row = (await session.execute(select(JessCalendarRow).with_for_update())).scalar_one_or_none()
        if row is None:
            ids = {"id": uuid.uuid7(), "user_id": await require_user(session)}
            await session.execute(insert(JessCalendarRow).values(**ids, **values))
        elif any(getattr(row, name) != value for name, value in values.items()):
            await session.execute(update(JessCalendarRow).where(JessCalendarRow.id == row.id).values(**values))
        return Done("Set up the Jess calendar", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls(provider=Provider.GOOGLE, account_id="1001", external_id="jess@group.calendar.google.com")


class BlockEvent(BaseModel):
    """The event written for a block, by the provider's ids. Both None once it is deleted."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    block_id: UUID
    calendar_id: str | None
    event_id: str | None


class LinkBlocks(Command[None]):
    """Each block's event. It goes with the write of those events (`jess.commands.calendars.writing`)."""

    command = "calendars.link_blocks"
    links: tuple[BlockEvent, ...]
    # What was done, in plain words
    summary: str
    space_id: UUID | None = None

    async def apply(self, session: AsyncSession) -> Done[None]:
        for link in self.links:
            values = {"google_calendar_id": link.calendar_id, "google_event_id": link.event_id}
            linked = update(PlannedBlock).where(PlannedBlock.id == link.block_id).values(**values)
            if (await session.execute(linked.returning(PlannedBlock.id))).first() is None:
                raise BlockNotFoundError
        return Done(self.summary, None, space_id=self.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        block_id = await example_block(session)
        link = BlockEvent(block_id=block_id, calendar_id="jess@group.calendar.google.com", event_id="block1")
        return cls(links=(link,), summary="Planned the outline")


async def example_block(session: AsyncSession) -> UUID:
    """A planned block, as planning (M5) will write it."""
    from jess.commands.items.create import example_item  # noqa: PLC0415 - items read reminders, which read calendars
    from jess.commands.layer import Actor, ChangeSetRow, recording  # noqa: PLC0415

    item, block_id = await example_item(session, "Write the outline"), uuid.uuid7()
    async with recording(session, ChangeSetRow(actor=Actor.JESS, summary="Planned")):
        ids = {"id": block_id, "user_id": await require_user(session), "item_id": item.id}
        await session.execute(insert(PlannedBlock).values(**ids, kind="work", on_date=func.current_date()))
    return block_id
