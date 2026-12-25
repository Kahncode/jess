"""The planned blocks and their events: what is there now, and the version of each event that a write is for."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars import journal
from jess.commands.calendars.writes import EventWrite, WritableCalendar, new_event_id
from jess.db.calendar_models import CalendarEventRow
from jess.db.calendar_write_models import CalendarWrite
from jess.db.connection_models import CalendarRow
from jess.providers.writing import EventContent


@dataclass(frozen=True)
class BlockNow:
    id: UUID
    item_id: UUID
    kind: str
    starts_at: datetime | None
    ends_at: datetime | None
    on_date: date | None
    pinned: bool
    event_id: str | None


@dataclass(frozen=True)
class KnownEvent:
    """The event of a block, as Jess last knew it."""

    etag: str
    content: EventContent
    # The title Jess gave it: another one is yours, and stays
    title_given: str


async def events_known(
    session: AsyncSession, calendar: WritableCalendar, event_ids: Collection[str]
) -> dict[str, KnownEvent]:
    """
    What each event is to be changed from: its version by Jess's last write, or a later one of yours that a sync found.

    A version the journal knows is Jess's own, however old the copy that holds it.
    """
    write = CalendarWrite
    query = select(write).where(
        write.calendar_id == calendar.external_id, write.event_id.in_(event_ids), write.state == "done"
    )
    last: dict[str, CalendarWrite] = {}
    versions: dict[str, set[str | None]] = {}
    ordered = query.order_by(write.id).execution_options(populate_existing=True)
    for row in (await session.execute(ordered)).scalars():
        last[row.event_id] = row
        versions.setdefault(row.event_id, set()).update((row.etag_before, row.etag_after))
    copies = (
        select(CalendarEventRow)
        .join(CalendarRow, CalendarRow.id == CalendarEventRow.calendar_id)
        .where(CalendarRow.external_id == calendar.external_id, CalendarEventRow.external_id.in_(last))
        .execution_options(populate_existing=True)
    )
    copied = {row.external_id: row for row in (await session.execute(copies)).scalars()}
    found = {}
    for event_id, row in last.items():
        content = journal.noted(row).after
        if content is None or row.etag_after is None:
            continue
        copy = copied.get(event_id)
        if copy is None or copy.etag in versions[event_id]:
            found[event_id] = KnownEvent(row.etag_after, content, content.title)
        else:
            found[event_id] = KnownEvent(copy.etag, _as_copied(content, copy), content.title)
    return found


def _as_copied(content: EventContent, copy: CalendarEventRow) -> EventContent:
    """With the words you gave it since, where Jess can write them back."""
    yours = {name: getattr(copy, name) for name in ("title", "description", "place", "busy")}
    try:
        return EventContent.model_validate(dict(content) | yours)
    except ValidationError:
        return content


def event_title(title: str) -> str:
    """An item's title as an event may have it: without control characters."""
    return " ".join("".join(char if char.isprintable() else " " for char in title).split())


@dataclass(frozen=True)
class Placing:
    """A block and the times it is to have, with the event it has already."""

    block_id: UUID
    item_id: UUID
    title: str
    starts_at: datetime
    ends_at: datetime
    event_id: str | None = None


def written_at(known: KnownEvent, to: Placing) -> EventContent:
    """The event at other times. Its description, its place and a title you gave it stay."""
    title = event_title(to.title) if known.content.title == known.title_given else known.content.title
    at = {"title": title, "starts_at": to.starts_at, "ends_at": to.ends_at, "starts_on": None, "ends_on": None}
    return EventContent.model_validate(dict(known.content) | at)


async def place_events(
    session: AsyncSession, calendar: WritableCalendar, places: Sequence[Placing]
) -> dict[UUID, EventWrite]:
    """The write of each block's event, by block: the same event changed, or a new one for a block that has none."""
    known = await events_known(session, calendar, [each.event_id for each in places if each.event_id])
    writes = {}
    for to in places:
        event = known.get(to.event_id) if to.event_id else None
        if event is None or to.event_id is None:
            title = event_title(to.title)
            new = EventContent(item_id=to.item_id, title=title, starts_at=to.starts_at, ends_at=to.ends_at)
            writes[to.block_id] = EventWrite(calendar, new_event_id(), new)
        else:
            writes[to.block_id] = EventWrite(calendar, to.event_id, written_at(event, to), etag=event.etag)
    return writes


async def delete_events(
    session: AsyncSession, calendar: WritableCalendar, event_ids: Collection[str]
) -> list[EventWrite]:
    known = await events_known(session, calendar, event_ids)
    return [EventWrite(calendar, event_id, None, etag=event.etag) for event_id, event in known.items()]
