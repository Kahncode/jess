"""Reading an account's calendars and their events from the provider: what each gave, or what stopped it."""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from jess.providers.calendars import AccountCalendars, CalendarProvider
from jess.providers.events import Period, ReadEvents, TokenRefusedError
from jess.providers.problems import OF_ONE_CALENDAR, ProviderError, UnreachableError

# For a whole account: a provider that hangs is one that doesn't answer
READ_SECONDS = 120
# 30 days back to 12 months ahead (D68), and a day more on each side: a whole day starts at another time in each time
# zone, so a copy that ends within one isn't sure of it
BACK, AHEAD, MARGIN = timedelta(days=30), timedelta(days=366), timedelta(days=1)


def period_to_copy(now: datetime) -> Period:
    """Whole days, so two reads of one day cover the same."""
    today = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    # Today itself, whole, is ahead
    return Period(starts_at=today - BACK - MARGIN, ends_at=today + AHEAD + 2 * MARGIN)


@dataclass(frozen=True)
class EventsRead:
    read: ReadEvents
    # The period of a whole read, None for one of the changes
    whole: Period | None


@dataclass(frozen=True)
class AccountRead:
    # None: nothing was read, and `error` says why
    calendars: AccountCalendars | None = None
    error: ProviderError | None = None
    # By the calendar's id at the provider
    events: Mapping[str, EventsRead | ProviderError] = field(default_factory=dict)


async def read_account(
    provider: CalendarProvider, tokens: Mapping[str, str], period: Period, refused: ProviderError | None = None
) -> AccountRead:
    """
    Every calendar of the account now, and the events of each: what changed for one with a token, else all of them.

    One calendar that can't be read leaves the others. A problem of the whole account ends the reading there: `refused`,
    if it is known before.
    """
    deadline = asyncio.get_running_loop().time() + READ_SECONDS
    try:
        async with asyncio.timeout_at(deadline):
            calendars = await provider.list_calendars()
    except ProviderError as error:
        return AccountRead(error=error)
    except TimeoutError:
        return AccountRead(error=UnreachableError())
    events: dict[str, EventsRead | ProviderError] = {}
    for calendar in calendars.calendars:
        if refused is None:
            try:
                async with asyncio.timeout_at(deadline):
                    token = tokens.get(calendar.external_id)
                    events[calendar.external_id] = await _read_events(provider, calendar.external_id, token, period)
            except ProviderError as error:
                events[calendar.external_id] = error
                refused = None if error.problem in OF_ONE_CALENDAR else error
            except TimeoutError:
                events[calendar.external_id] = UnreachableError()
        else:
            events[calendar.external_id] = refused
    return AccountRead(calendars=calendars, events=events)


async def _read_events(provider: CalendarProvider, calendar_id: str, token: str | None, period: Period) -> EventsRead:
    if token is not None:
        try:
            return EventsRead(await provider.read_changes(calendar_id, token), whole=None)
        except TokenRefusedError:
            pass
    return EventsRead(await provider.read_events(calendar_id, period), whole=period)
