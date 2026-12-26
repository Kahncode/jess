"""
Writing a set of events (tech §3.6): all of them, with what records them in Jess, or none.

Each event is read first, and nothing is written when one isn't as Jess read it. The set is then noted in the journal,
written one event after the other, each read back and compared, and recorded by a command in the caller's transaction:
its change set, whose undo puts the events back (`undoing`). When anything fails, those written are taken back, and what
couldn't be is named. A set cut short by a stop is still in the journal, and `settling` checks it.

In a run, nothing is sent once its token isn't current, and only the Jess calendar is written to: `YourCalendarError`
otherwise. A run changes your own events by an effect alone (`jess.commands.own_events`). What a stopped run had written already is taken back by Jess itself, outside the run.

No row is written before the provider has answered everything, so the live stream never waits for it.
"""

import uuid
from collections.abc import Awaitable, Callable, Collection, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars import journal
from jess.commands.calendars.events import Providers, as_read
from jess.commands.calendars.syncing import wait_for_syncs
from jess.commands.calendars.writes import CalendarWriteFailedError, EventWrite, Left, LeftEvent, Noted
from jess.commands.layer import Actor, Command, CommandError, Executed, execute, record_failure
from jess.commands.secrets.client import SecretsClient
from jess.db.connection_models import Connection
from jess.db.fencing import RunStoppedError, check_fence, fence_of, fenced
from jess.db.pause import refuse_while_read_only
from jess.providers.problems import ProviderError
from jess.providers.writing import EventChangedError, KeptEvent, WriteError


async def write_events[T](  # noqa: PLR0913 - what a command's run takes, and the events
    session: AsyncSession,
    client: SecretsClient,
    writes: Sequence[EventWrite],
    command: Command[T],
    *,
    actor: Actor,
    now: datetime,
) -> Executed[T]:
    """
    Write the events, then run the command that records them, as one change set.

    The command must change something, such as the blocks' events (`LinkBlocks`): undo goes through its change set.
    Raises `CalendarWriteFailedError`, or what the command raised: the calendars are then as before, but for what the
    error's `left` names.
    """

    async def finish() -> tuple[UUID, Executed[T]]:
        done = await execute(session, command, actor=actor)
        if done.change_set_id is None:
            msg = f"{command.command} recorded nothing, so the events it goes with could not be undone"
            raise RuntimeError(msg)
        return done.change_set_id, done

    return await carry_out(session, client, writes, finish, now)


class YourCalendarError(CommandError):
    """A run asked for a write in a calendar of yours, which none makes beside the effects."""

    status = 403
    code = "your_calendar"

    def __init__(self) -> None:
        super().__init__("Your own events change only as an effect, which is decided first")


@dataclass
class _Progress:
    """What may have been written so far, with each event's version after it: None while unknown."""

    # The event being written, or the last one
    event_id: str | None = None
    tried: list[tuple[Noted, str | None]] = field(default_factory=list)


async def carry_out[T](
    session: AsyncSession,
    client: SecretsClient,
    writes: Sequence[EventWrite],
    finish: Callable[[], Awaitable[tuple[UUID, T]]],
    now: datetime,
) -> T:
    """Write the events, then `finish`, which gives the change set that holds them. Taken back if either fails."""
    await refuse_while_read_only(session)
    if fence_of(session) is not None and any(write.calendar.main or write.calendar.yours for write in writes):
        raise YourCalendarError
    await check_fence(session)
    await hold_syncs(session, {write.calendar.account_id for write in writes})
    providers, ready = await _read_first(session, client, writes)
    set_id = await journal.note(session, [write for write, _ in ready], now)
    await journal.lock_writes(session)
    if not await journal.is_open(session, set_id):
        raise CalendarWriteFailedError(EventChangedError())
    progress = _Progress()
    try:
        for write, kept in ready:
            await check_fence(session)
            await _write(providers, write, kept, progress)
        # Failed, it lets go of the rows it wrote: the transaction beside, which writes some too, would wait forever
        async with session.begin_nested():
            # A Stop from now on waits until this is committed: the events are never without their record
            await check_fence(session, hold=True)
            change_set_id, value = await finish()
            etags = {write.id: etag for write, etag in progress.tried}
            await journal.close_done(session, change_set_id, etags, now)
    except Exception as error:
        left = await _take_back(session, await _outside_run(session, client, providers), ready, progress, now)
        if left or isinstance(error, ProviderError | WriteError):
            raise CalendarWriteFailedError(error, _stopped_at(error, progress), left) from error
        raise
    return value


async def hold_syncs(session: AsyncSession, accounts: Collection[str]) -> None:
    """
    No sync of these accounts runs until the transaction ends, so none takes an event of before the writes for yours.

    A transaction that also locks blocks calls it first: a sync and what follows it take the locks in that order.
    """
    query = select(Connection.id).where(Connection.account_id.in_(accounts))
    await wait_for_syncs(session, (await session.execute(query)).scalars().all())


async def _outside_run(session: AsyncSession, client: SecretsClient, providers: Providers) -> Providers:
    """What takes the writes back: Jess's own, since `secrets` refuses a stopped run's."""
    if not client.in_run:
        return providers
    with fenced(session, None):
        try:
            return await Providers.of(session, client.outside_run(), set(providers.by_account))
        except ProviderError:
            return providers


async def _write(providers: Providers, write: Noted, kept: KeptEvent | None, progress: _Progress) -> None:
    progress.event_id = write.event_id
    progress.tried.append((write, None))
    try:
        sent = await providers.send(write.calendar, write.event_id, kept, write.after)
    except ProviderError, WriteError, RunStoppedError:
        # Refused, so it wasn't made: whatever the event says now is yours, never to be taken back
        progress.tried.pop()
        raise
    after = await providers.read_back(write.calendar, write.event_id, write.after, sent.unanswered)
    progress.tried[-1] = (write, after.etag if after else None)


async def _read_first(
    session: AsyncSession, client: SecretsClient, writes: Sequence[EventWrite]
) -> tuple[Providers, list[tuple[Noted, KeptEvent | None]]]:
    event_id = None
    try:
        providers = await Providers.of(session, client, {write.calendar.account_id for write in writes})
        ready = []
        for write in writes:
            event_id = write.event_id
            kept = await providers.read(write.calendar, event_id)
            ready.append((as_read(write, kept, uuid.uuid7()), kept))
    except (ProviderError, WriteError) as error:
        raise CalendarWriteFailedError(error, event_id) from error
    return providers, ready


def _stopped_at(error: Exception, progress: _Progress) -> str | None:
    """The event being written when it failed: none when all were, and recording them failed."""
    return progress.event_id if isinstance(error, ProviderError | WriteError) else None


async def _take_back(
    session: AsyncSession,
    providers: Providers,
    ready: Sequence[tuple[Noted, Any]],
    progress: _Progress,
    now: datetime,
) -> list[LeftEvent]:
    """Take back what was written, the last first. What couldn't be is told in Activity, and what isn't known is checked again."""
    states, left, versions = {write.id: "taken_back" for write, _ in ready}, [], []
    for write, etag in reversed(progress.tried):
        back = await providers.take_back(write, etag)
        versions.append((write, back.etag))
        if back.left is not None:
            left.append(write.left(back.left))
            states[write.id] = "left" if back.left is Left.CHANGED else "open"
    async with journal.beside(session) as own:
        await journal.close(own, states, now)
        for write, etag in versions:
            await journal.version_follows(own, write.calendar.external_id, write.event_id, write.etag_before, etag)
        if left:
            await tell_left(own, left)
    return left


async def tell_left(session: AsyncSession, left: Sequence[LeftEvent]) -> None:
    summary = "Couldn't take back all of a change to your calendar that failed"
    why = {Left.CHANGED: "it changed meanwhile", Left.UNKNOWN: "no answer yet, I'll check again"}
    failure = "; ".join(f'"{each.title}" stays {each.was}: {why[each.why]}' for each in left)
    await record_failure(session, actor=Actor.JESS, summary=summary, failure=failure)
