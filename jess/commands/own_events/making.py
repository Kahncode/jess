"""
Reading one of your events before it is changed, and changing it, once (tech §1.5, §5.1).

A write without an answer isn't made again: the event is read, and says whether it was made. When it can't be read
either, the effect is left `uncertain`, which asks you.
"""

from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid7

from sqlalchemy import select

from jess.commands.calendars import journal
from jess.commands.calendars.events import Providers, says
from jess.commands.calendars.writes import Noted, WritableCalendar
from jess.commands.connections.reading import save_reading
from jess.commands.effects.actions import Doing, EffectFailedError
from jess.commands.layer import Actor, Command, CommandError, execute
from jess.commands.own_events.recording import RecordEventChange, RecordToldChange
from jess.db.connection_models import Connection
from jess.providers.calendars import CalendarProvider
from jess.providers.problems import PASSING, ProviderError, UnreachableError
from jess.providers.writing import EventChangedError, EventContent, KeptEvent, WriteError

_CHANGED = "The event changed meanwhile, so I left it as it is"


class NoAnswerFromCalendarError(CommandError):
    """The write may have been made: only what became of it tells whether it is `uncertain`."""

    code = "calendar_no_answer"

    def __init__(self) -> None:
        super().__init__("The calendar didn't answer")


async def provider_of(doing: Doing, calendar: WritableCalendar) -> CalendarProvider:
    """Raises `EffectFailedError` when the account can't be used."""
    with nothing_written():
        async with doing.work.transaction() as session:
            return (await Providers.of(session, doing.client, {calendar.account_id})).by_account[calendar.account_id]


async def read_yours(
    doing: Doing, calendar: WritableCalendar, event_id: str
) -> tuple[CalendarProvider, KeptEvent, EventContent]:
    """An event of yours as it is now. Raises `EffectFailedError` for one that is gone, or that isn't yours to change."""
    provider = await provider_of(doing, calendar)
    with nothing_written():
        kept = await provider.read_event(calendar.ref, event_id)
    if kept is None or kept.deleted:
        why = "The event is no longer in the calendar"
    elif kept.made_by_jess:
        why = "This is a block of mine, not an event of yours: move the block"
    elif not kept.yours:
        why = "Someone else organizes this event, so only they can change it"
    elif kept.guests is None:
        why = "Google doesn't say who all the guests are, so I leave this event alone"
    elif kept.content is None:
        why = "This event holds more than I could put back, so I leave it alone"
    else:
        return provider, kept, kept.content
    raise EffectFailedError(why)


@contextmanager
def nothing_written() -> Iterator[None]:
    """What stops a read, or a write that was refused, in words of its own."""
    try:
        yield
    except EventChangedError:
        raise EffectFailedError(_CHANGED) from None
    except WriteError:
        words = "Google or my own rules don't let me change this event"
        raise EffectFailedError(words) from None
    except ProviderError as error:
        passing = error.problem in PASSING
        words = "Google isn't answering now" if passing else "I can't use this Google account now: look in Connections"
        raise EffectFailedError(words) from None


@dataclass(frozen=True)
class Written:
    """A change that was made: for the note its undo needs, and the row it leaves."""

    calendar: WritableCalendar
    event_id: str
    before: EventContent | None
    after: EventContent | None
    etag_before: str | None
    summary: str
    space_id: UUID
    told: bool
    adds_guests: tuple[str, ...] = ()
    removes_guests: tuple[str, ...] = ()

    def is_made(self, now: KeptEvent | None) -> bool:
        """Whether the event says it was, the guests included."""
        guests = {each.lower() for each in (now.guests or ())} if now else set[str]()
        return says(now, self.after) and guests.issuperset(self.adds_guests) and guests.isdisjoint(self.removes_guests)


async def write_once(
    provider: CalendarProvider, written: Written, send: Callable[[], Awaitable[str | None]]
) -> str | None:
    """The event's version after the write, None once it is deleted."""
    try:
        return await send()
    except UnreachableError:
        pass  # read below: it may have been made
    except WriteError, ProviderError:
        with nothing_written():
            raise
    try:
        now = await provider.read_event(written.calendar.ref, written.event_id)
    except ProviderError:
        raise NoAnswerFromCalendarError from None
    if not written.is_made(now):
        raise NoAnswerFromCalendarError
    return now.etag if now and written.after else None


async def record(
    doing: Doing,
    written: Written,
    etag: str | None,
    started: datetime,
    command: Callable[..., Command[None]] | None = None,
) -> None:
    """
    In the change set of the run's turn, unless guests were told. The calendar's copy follows at its next sync, now.

    `command`: what records it, when the change says more than itself.
    """
    command = command or (RecordToldChange if written.told else RecordEventChange)
    calendar = written.calendar
    said = command(
        effect_id=UUID(doing.key),
        calendar_id=calendar.external_id,
        event_id=written.event_id,
        summary=written.summary,
        space_id=written.space_id,
    )
    noted = Noted(uuid7(), calendar, written.event_id, written.before, written.after, written.etag_before)
    async with doing.work.transaction() as session:
        done = await execute(session, said, actor=Actor.JESS)
        assert done.change_set_id is not None  # noqa: S101 - it adds a row
        await journal.note_yours(session, done.change_set_id, [(noted, etag)], started)
        query = select(Connection.id).where(Connection.account_id == calendar.account_id)
        if (connection_id := (await session.execute(query)).scalar_one_or_none()) is not None:
            await save_reading(session, connection_id, {"next_read_at": datetime.now(UTC)})
