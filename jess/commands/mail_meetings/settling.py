"""When an agreed meeting is, how long it lasts and with whom: by code, from what the emails say (features §14)."""

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from statistics import median
from zoneinfo import ZoneInfo

from sqlalchemy import Text, literal, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.people.from_mail import is_nobody
from jess.db.calendar_models import CalendarEventRow
from jess.db.connection_models import CalendarRow
from jess.db.mail_meeting_models import MailMeeting
from jess.providers.calendars import Role
from jess.providers.events import Reply
from jess.providers.mail import Headers, Person

_AN_HOUR = 60
# Of the last meetings with them, and how many make a habit
_LOOKED_AT, _ENOUGH = 20, 2
_STEP = 5


@dataclass(frozen=True)
class When:
    starts_at: datetime
    ends_at: datetime


def moment_of(day: date, at: time, zone: ZoneInfo) -> datetime | None:
    """None for a time the clocks skip there that day, or show twice: it is asked, as no guess is right."""
    local = datetime.combine(day, at.replace(second=0, microsecond=0), zone)
    if local.utcoffset() != local.replace(fold=1).utcoffset():
        return None
    return local.astimezone(UTC)


def clocks_of(meeting: MailMeeting, yours: ZoneInfo) -> ZoneInfo:
    """Those its day and its time are on: of the zone the emails name, else yours."""
    return ZoneInfo(meeting.zone) if meeting.zone else yours


async def usual_minutes(session: AsyncSession, people: Collection[str], now: datetime) -> int:
    """As long as your last meetings with all of them were, an hour when there were none to tell."""
    event = CalendarEventRow
    whom = literal(sorted(people), ARRAY(Text))
    query = (
        select(event.uid, event.starts_at, event.ends_at)
        .join(CalendarRow, CalendarRow.id == event.calendar_id)
        .where(CalendarRow.role == Role.OWNER, event.starts_at < now, event.ends_at > event.starts_at)
        .where(event.reply.is_distinct_from(Reply.DECLINED), event.guests.op("@>")(whom))
        .order_by(event.starts_at.desc())
        .limit(_LOOKED_AT)
    )
    # A meeting in two of your calendars is one
    lengths = {
        (uid, starts): (ends - starts) / timedelta(minutes=1)
        for uid, starts, ends in await session.execute(query)
        if starts and ends
    }
    if len(lengths) < _ENOUGH:
        return _AN_HOUR
    return max(_STEP, round(median(lengths.values()) / _STEP) * _STEP)


def others_in(last: Headers, own: Collection[str]) -> list[Person]:
    """Whom an email is between, but you and machines: who sent it, and whom it is to."""
    everyone: Iterable[Person] = (*((last.sender,) if last.sender else ()), *last.to, *last.cc)
    found = dict[str, Person]()
    for each in everyone:
        address = each.address.lower()
        if address not in own and not is_nobody(address):
            found.setdefault(address, Person(address, each.name))
    return list(found.values())
