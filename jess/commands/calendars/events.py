"""One event brought to what it is to say, or put back, through the provider: each write is read back and compared."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.writes import EventWrite, Left, Noted, WritableCalendar
from jess.commands.connections.broker import calendars_through
from jess.commands.connections.reading import signed_in
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import SecretsUnavailableError, VaultCannotOpenError
from jess.db.connection_models import Connection
from jess.providers.calendars import CalendarProvider
from jess.providers.problems import NotSignedInError, ProviderError, UnreachableError
from jess.providers.writing import (
    EventChangedError,
    EventContent,
    KeptEvent,
    NotAsWrittenError,
    WriteError,
)


@dataclass(frozen=True)
class Providers:
    """The way to each account the writes go through."""

    by_account: dict[str, CalendarProvider]

    @classmethod
    async def of(cls, session: AsyncSession, client: SecretsClient, accounts: set[str]) -> Providers:
        """Raises a `ProviderError` when one can't be used: `NotSignedInError` for one that isn't connected."""
        found = {}
        for account_id in sorted(accounts):
            query = select(Connection).where(Connection.account_id == account_id)
            if (row := (await session.execute(query)).scalar_one_or_none()) is None:
                raise NotSignedInError
            try:
                found[account_id] = calendars_through(client, await signed_in(session, client, row))
            except SecretsUnavailableError, VaultCannotOpenError:
                raise UnreachableError from None
        return cls(found)

    async def read(self, calendar: WritableCalendar, event_id: str) -> KeptEvent | None:
        return await self.by_account[calendar.account_id].read_event(calendar.ref, event_id)

    async def bring(
        self, calendar: WritableCalendar, event_id: str, kept: KeptEvent | None, to: EventContent | None
    ) -> KeptEvent | None:
        """Write what the event, as it was read (`kept`), is to say, or delete it. The event read back."""
        return await self.read_back(calendar, event_id, to, await self.send(calendar, event_id, kept, to))

    async def send(
        self, calendar: WritableCalendar, event_id: str, kept: KeptEvent | None, to: EventContent | None
    ) -> UnreachableError | None:
        """
        Ask for the write. Raises when it was refused: nothing was written.

        One without an answer, which is returned, isn't made again: `read_back` says whether it was made.
        """
        provider = self.by_account[calendar.account_id]
        try:
            if kept is None and to is not None:
                await provider.create_event(calendar.ref, event_id, to)
            elif kept is not None and to is not None:
                await provider.change_event(calendar.ref, event_id, kept.etag, to)
            elif kept is not None:
                await provider.delete_event(calendar.ref, event_id, kept.etag)
        except UnreachableError as error:
            return error
        return None

    async def read_back(
        self, calendar: WritableCalendar, event_id: str, to: EventContent | None, unanswered: UnreachableError | None
    ) -> KeptEvent | None:
        """The event after the write. Raises when it doesn't say what was written, or can't be read."""
        now = await self.read(calendar, event_id)
        if not says(now, to):
            raise unanswered or NotAsWrittenError
        return now

    async def take_back(self, write: Noted, etag: str | None = None) -> Left | None:
        """
        Put the event back as it was before the write, if the write was made. What stopped that, None once it is so.

        Only what the write left is changed: `etag` is its version, when known; otherwise the event must say exactly
        what was written.
        """
        try:
            now = await self.read(write.calendar, write.event_id)
            if says(now, write.before):
                return None
            if not says(now, write.after) or (etag is not None and now is not None and now.etag != etag):
                return Left.CHANGED
            await self.bring(write.calendar, write.event_id, now, write.before)
        except WriteError:
            return Left.CHANGED
        except ProviderError:
            return Left.UNKNOWN
        return None


def says(kept: KeptEvent | None, content: EventContent | None) -> bool:
    if kept is None or kept.deleted:
        return content is None
    return content is not None and kept.content == content


def as_read(write: EventWrite, kept: KeptEvent | None, write_id: UUID) -> Noted:
    """The write with what it replaces. Raises `EventChangedError` when the event isn't as it was read."""
    if write.brings_back:
        expected = kept is not None and kept.deleted
    elif write.etag is None:
        expected = kept is None
    else:
        # One that says more than Jess could write back is left alone
        expected = kept is not None and not kept.deleted and kept.etag == write.etag and kept.content is not None
    if not expected:
        raise EventChangedError
    before = kept.content if kept is not None and not kept.deleted else None
    return Noted(write_id, write.calendar, write.event_id, before, write.content, write.etag)
