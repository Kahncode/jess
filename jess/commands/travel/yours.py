"""Travel you moved or deleted in Google (features §7): from then on it stays as you left it."""

from datetime import datetime, timedelta
from typing import Self

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars import journal
from jess.commands.calendars.events import Providers
from jess.commands.calendars.writes import Noted
from jess.commands.calendars.writing import hold_syncs
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.planning.following import as_noted
from jess.commands.secrets.client import SecretsClient
from jess.commands.travel.rows import TripRow, example_row, save_example, save_rows
from jess.db.calendar_models import CalendarEventRow, CalendarSync
from jess.db.calendar_write_models import CalendarWrite
from jess.db.connection_models import CalendarRow
from jess.db.planning_models import TravelBlock
from jess.providers.writing import EventContent, KeptEvent

# A trip that ended before may have left the copy
_RECENT = timedelta(days=1)


class TakeOverTravel(Command[None]):
    """Your own changes to Jess's travel, as they are now. Jess no longer touches these."""

    command = "travel.follow_google"
    rows: tuple[TripRow, ...]

    async def apply(self, session: AsyncSession) -> Done[None]:
        await save_rows(session, self.rows)
        deleted = sum(each.google_event_id is None for each in self.rows)
        moved = len(self.rows) - deleted
        said = [f"{verb} {count} of its trips" for verb, count in (("moved", moved), ("deleted", deleted)) if count]
        return Done(f"Travel: you {' and '.join(said)} in Google", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        row = example_row()
        await save_example(session, row)
        return cls(rows=(_deleted(row),))


async def elsewhere(session: AsyncSession, now: datetime) -> list[TripRow]:
    """The trips whose event isn't where Jess wrote it, in the copy, but for those a write under way may explain."""
    row, event, write = TravelBlock, CalendarEventRow, CalendarWrite
    here = exists().where(
        event.calendar_id == CalendarRow.id,
        event.external_id == row.google_event_id,
        event.starts_at == row.starts_at,
        event.ends_at == row.ends_at,
    )
    under_way = exists().where(
        write.calendar_id == row.google_calendar_id, write.event_id == row.google_event_id, write.state == "open"
    )
    query = (
        select(row)
        .join(CalendarRow, CalendarRow.external_id == row.google_calendar_id)
        .join(CalendarSync, CalendarSync.calendar_id == CalendarRow.id)
        .where(CalendarRow.main, CalendarSync.last_read_at.is_not(None), CalendarSync.problem.is_(None))
        .where(~row.yours, row.ends_at > now - _RECENT)
        .where(~here.correlate(CalendarRow, row), ~under_way.correlate(row))
        .order_by(row.id)
        .execution_options(populate_existing=True)
    )
    rows = (await session.execute(query)).scalars()
    return [TripRow.model_validate({name: getattr(each, name) for name in TripRow.model_fields}) for each in rows]


async def take_over(session: AsyncSession, client: SecretsClient, now: datetime) -> None:
    """Keep what you changed. Google decides: the copy may be older than Jess's last write (`planning.following`)."""
    if not (found := await elsewhere(session, now)):
        return
    accounts = {each.account_id for each in found if each.account_id}
    await hold_syncs(session, accounts)
    providers = await Providers.of(session, client, accounts)
    rows: list[TripRow] = []
    writes: list[tuple[Noted, str | None]] = []
    for each in await elsewhere(session, now):
        if (calendar := each.written_in) is None or each.google_event_id is None or each.account_id not in accounts:
            continue
        kept = await providers.read(calendar, each.google_event_id)
        if (left := _as_left(each, kept)) is None:
            continue
        rows.append(left)
        after = kept.content if kept is not None and not kept.deleted else None
        if (write := await as_noted(session, calendar, each.google_event_id, after)) is not None:
            writes.append((write, kept.etag if kept is not None and after is not None else None))
    if not rows:
        return
    done = await execute(session, TakeOverTravel(rows=tuple(rows)), actor=Actor.YOU)
    if done.change_set_id is not None and writes:
        await journal.note_yours(session, done.change_set_id, writes, now)


def _as_left(row: TripRow, kept: KeptEvent | None) -> TripRow | None:
    """None when it is where Jess wrote it, or says something Jess can't read."""
    if kept is None or kept.deleted:
        return _deleted(row)
    if (event := kept.content) is None or _same_times(row, event):
        return None
    if event.starts_at is None or event.ends_at is None or event.starts_at >= event.ends_at:
        # On a whole day, or without length: yours all the same, at no time Jess knows better
        return row.model_copy(update={"yours": True})
    return row.model_copy(update={"yours": True, "starts_at": event.starts_at, "ends_at": event.ends_at})


def _same_times(row: TripRow, event: EventContent) -> bool:
    return (event.starts_at, event.ends_at) == (row.starts_at, row.ends_at)


def _deleted(row: TripRow) -> TripRow:
    names = ("starts_at", "ends_at", "account_id", "google_calendar_id", "google_event_id")
    return row.model_copy(update=dict.fromkeys(names) | {"yours": True})
