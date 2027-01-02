"""A meeting as a search for its notes knows it: from your calendars as they are now, whichever of them it is in."""

import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.calendars.saving import your_addresses
from jess.commands.people.views import Channel
from jess.commands.routines.events import MEETING
from jess.db.calendar_models import CalendarEventRow
from jess.db.connection_models import CalendarRow
from jess.db.people_models import ContactAddress, Person
from jess.providers.calendars import Role
from jess.providers.files import OfEvent
from shared.calendar_contract import MAIN

_KEY = re.compile(rf"{MEETING}(.+):(\d{{4}}-\d\d-\d\d .+)", re.DOTALL)


@dataclass(frozen=True)
class Meeting:
    # The same for one meeting in several of your calendars
    key: str
    event_id: UUID
    title: str
    # Someone else may have written the title
    untrusted: bool
    starts_at: datetime
    ends_at: datetime
    zone: ZoneInfo
    # The guests who aren't you, at any account of yours, in lower case, each with the name you know them by, or ""
    others: Mapping[str, str]
    yours: frozenset[str]
    # Each account it is in, with how that names it
    copies: tuple[tuple[UUID, OfEvent], ...]
    # The titles of what else you have at that time
    rivals: tuple[str, ...] = field(default=())


async def read_meeting(session: AsyncSession, key: str) -> Meeting | None:
    """None: it isn't in your calendars any more, or not at that time."""
    if (said := _KEY.fullmatch(key)) is None:
        return None
    uid, starts_at = said[1], datetime.fromisoformat(said[2])
    event = CalendarEventRow
    query = (
        select(event, CalendarRow)
        .join(CalendarRow, CalendarRow.id == event.calendar_id)
        .where(func.coalesce(event.uid, event.external_id) == uid, event.starts_at == starts_at)
        .where(CalendarRow.role == Role.OWNER)
        .order_by(event.id)
        .execution_options(populate_existing=True)
    )
    rows = (await session.execute(query)).all()
    if not rows or rows[0][0].starts_at is None or rows[0][0].ends_at is None:
        return None
    first, yours = rows[0][0], await your_addresses(session)
    others = {each.lower() for row, _ in rows for each in row.guests} - yours
    return Meeting(
        key=key,
        event_id=first.id,
        title=first.title,
        untrusted=first.untrusted,
        starts_at=starts_at,
        ends_at=rows[0][0].ends_at,
        zone=await zone_or_utc(session),
        others=await _named(session, others),
        yours=yours,
        copies=tuple(
            (calendar.connection_id, OfEvent(MAIN if calendar.main else calendar.external_id, row.external_id))
            for row, calendar in rows
        ),
        rivals=await _rivals(session, rows[0][0], [row.id for row, _ in rows]),
    )


async def _named(session: AsyncSession, addresses: Collection[str]) -> dict[str, str]:
    """A claimed address is nobody's."""
    address = func.lower(ContactAddress.address)
    query = (
        select(address, Person.name)
        .join(Person, Person.id == ContactAddress.person_id)
        .where(ContactAddress.channel == Channel.EMAIL, ContactAddress.claimed_by.is_(None), address.in_(addresses))
    )
    names = {row[0]: row[1] for row in await session.execute(query)}
    return {each: names.get(each, "") for each in sorted(addresses)}


async def _rivals(session: AsyncSession, meeting: CalendarEventRow, its_own: Sequence[UUID]) -> tuple[str, ...]:
    event = CalendarEventRow
    query = select(event.title).where(
        event.id.not_in(its_own), event.starts_at < meeting.ends_at, event.ends_at > meeting.starts_at
    )
    return tuple((await session.execute(query.order_by(event.id))).scalars())
