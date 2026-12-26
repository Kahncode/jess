"""
What a change to one of your events leaves in Jess: a row, in the change set of the turn that made it.

The note of the write goes with it (`calendar_writes`), so undoing the change set puts the event back, as for Jess's own
blocks. A change that guests were emailed about can't be undone: it is recorded apart, and the turn's Undo leaves it.
"""

import uuid
from typing import Self
from uuid import UUID

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Command, Done
from jess.db.calendar_write_models import EventChangeRow
from jess.db.user import require_user


class _Record(Command[None]):
    effect_id: UUID
    # The provider's ids
    calendar_id: str
    event_id: str
    # What was done, in plain words
    summary: str
    space_id: UUID | None = None

    async def _write(self, session: AsyncSession) -> Done[None]:
        ids = {"id": uuid.uuid7(), "user_id": await require_user(session)}
        values = {"effect_id": self.effect_id, "calendar_id": self.calendar_id, "event_id": self.event_id}
        await session.execute(insert(EventChangeRow).values(**ids, **values))
        return Done(self.summary, None, space_id=self.space_id)

    @classmethod
    def _dentist(cls) -> Self:
        said = 'Moved "Dentist" to Thu 24/12, 16:00'
        return cls(effect_id=uuid.uuid7(), calendar_id="alex@example.com", event_id="dentist", summary=said)


class RecordEventChange(_Record):
    command = "own_events.record"

    async def apply(self, session: AsyncSession) -> Done[None]:
        return await self._write(session)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls._dentist()


class RecordToldChange(_Record):
    """Of an event with guests, whom Google emailed."""

    command = "own_events.record_told"
    apart = True
    final = True

    async def apply(self, session: AsyncSession) -> Done[None]:
        return await self._write(session)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls._dentist()
