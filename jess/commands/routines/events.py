"""
What happened that a routine starts on (tech §3.13): new mail, a file you added, a meeting that ended.

Read from what Jess keeps of your mail, files and calendars, never from the providers, so what happened while it was down
is found once that is read again. Each has a key of its own: found twice, it is the same.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.saving import your_addresses
from jess.commands.routines.kinds import PartRow, RowLink
from jess.commands.routines.schedule import ConditionMet, FileAdded, MeetingEnded, NewMail, StartsOn
from jess.commands.routines.who import wanted
from jess.db.calendar_models import CalendarEventRow, CalendarSync
from jess.db.connection_models import CalendarRow, Connection
from jess.db.mail_models import EmailRow
from jess.db.source_models import KeptFile, SourceRow
from jess.providers.calendars import Role
from jess.providers.events import EventKind, Reply

MAIL, FILE, MEETING = "mail:", "file:", "meeting:"


@dataclass(frozen=True)
class Happened:
    key: str
    row: PartRow


def ids_of(keys: Sequence[str], kind: str) -> list[UUID]:
    """What the events of this kind are about."""
    return [UUID(each.removeprefix(kind)) for each in keys if each.startswith(kind)]


async def happened(session: AsyncSession, event: StartsOn, since: datetime, now: datetime) -> list[Happened]:
    """What happened since, the first first. A condition isn't found this way (`conditions`)."""
    if isinstance(event, NewMail):
        return await _mail(session, event, since)
    if isinstance(event, FileAdded):
        return await _files(session, since)
    return [] if isinstance(event, ConditionMet) else await _meetings(session, event, since, now)


async def _mail(session: AsyncSession, event: NewMail, since: datetime) -> list[Happened]:
    query = (
        select(EmailRow)
        .join(Connection, Connection.id == EmailRow.connection_id)
        .where(Connection.mail, ~EmailRow.sent, EmailRow.at > since)
        .order_by(EmailRow.at, EmailRow.id)
    )
    if event.who is None:
        # A newsletter starts nothing, unless you named who sends it
        query = query.where(~EmailRow.automatic)
    from_ = await wanted(session, event.who, event.project_id)
    emails = (await session.execute(query)).scalars()
    return [
        Happened(f"{MAIL}{each.id}", email_row(each))
        for each in emails
        if from_.takes([each.sender or ""], [each.sender_name])
    ]


def email_row(email: EmailRow) -> PartRow:
    who = email.sender_name or email.sender or "Someone"
    text = f"{who}: {email.subject}" if email.subject else who
    return PartRow(text=text, untrusted=True, at=email.at, link=RowLink(to="email", id=str(email.id)))


async def _files(session: AsyncSession, since: datetime) -> list[Happened]:
    # Not one that a run made, nor the notes of a meeting, which Jess found
    made = select(KeptFile.id).where(KeptFile.source_id == SourceRow.id).exists()
    query = (
        select(SourceRow)
        .where(SourceRow.kind != "meeting", SourceRow.storage == "snapshot", SourceRow.state == "ready", ~made)
        .where(SourceRow.created_at > since)
    )
    found = (await session.execute(query.order_by(SourceRow.created_at, SourceRow.id))).scalars()
    return [Happened(f"{FILE}{each.id}", file_row(each)) for each in found]


def file_row(source: SourceRow) -> PartRow:
    return PartRow(text=source.name, untrusted=True, note=f"The file {source.id}", at=source.created_at)


async def _meetings(session: AsyncSession, event: MeetingEnded, since: datetime, now: datetime) -> list[Happened]:
    """Those whose end a read of the calendar made since then still says."""
    row = CalendarEventRow
    query = (
        select(row)
        .join(CalendarRow, CalendarRow.id == row.calendar_id)
        .join(CalendarSync, CalendarSync.calendar_id == row.calendar_id)
        # On a calendar shared with you, it is somebody else's meeting
        .where(CalendarRow.role == Role.OWNER, ~row.made_by_jess, row.kind == EventKind.NORMAL)
        .where(func.cardinality(row.guests) > 0, row.reply.is_distinct_from(Reply.DECLINED))
        .where(row.ends_at > since, row.ends_at <= now, row.ends_at <= CalendarSync.last_read_at)
        .order_by(row.ends_at, row.id)
    )
    if event.calendar_id is not None:
        query = query.where(row.calendar_id == event.calendar_id)
    yours, with_ = await your_addresses(session), await wanted(session, event.who, event.project_id)
    found: dict[str, Happened] = {}
    for each in (await session.execute(query)).scalars():
        others = {guest.lower() for guest in each.guests} - yours
        if others and with_.takes(others, [each.title]):
            # One meeting is in the calendars of each of your accounts, under the same name
            key = f"{MEETING}{each.uid or each.external_id}:{each.starts_at}"
            found.setdefault(key, Happened(key, _meeting_row(each)))
    return list(found.values())


def _meeting_row(event: CalendarEventRow) -> PartRow:
    link = RowLink(to="event", id=str(event.id))
    return PartRow(
        text=event.title, untrusted=event.untrusted, note="Ended", at=event.starts_at, ends_at=event.ends_at, link=link
    )
