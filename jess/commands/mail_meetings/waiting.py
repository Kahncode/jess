"""
The threads where a time to meet is discussed (`mail_meetings`), and those to look at now.

An email that settles a time is looked at with its thread. One that only proposes a time is noted: your own answer may
settle it, and what you send is never sorted.
"""

import uuid
from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, exists, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import DecisionState
from jess.db.calendar_models import CalendarSync
from jess.db.connection_models import CalendarRow, Connection
from jess.db.mail_meeting_models import MailMeeting
from jess.db.mail_models import EmailRow
from jess.db.models import Decision
from jess.db.user import require_user
from shared.sign_in_contract import Permission

# In one run
MOST = 20


async def note_meeting(session: AsyncSession, email: EmailRow, *, settles: bool) -> None:
    """An email settles a time to meet, or proposes one."""
    state = "to_read" if settles else "proposed"
    of = {"connection_id": email.connection_id, "thread_id": email.thread_id, "state": state, "seen_at": email.at}
    new = insert(MailMeeting).values(id=uuid.uuid7(), user_id=await require_user(session), **of)
    there = [MailMeeting.connection_id, MailMeeting.thread_id]
    if settles:
        again = new.on_conflict_do_update(index_elements=there, set_={"state": state})
    else:
        # One to look at already stays so
        seen = {"state": state, "seen_at": func.greatest(MailMeeting.seen_at, email.at)}
        again = new.on_conflict_do_update(
            index_elements=there, set_=seen, where=MailMeeting.state.not_in(("to_read", "settled"))
        )
    await session.execute(again)


def _calendars_unread() -> Select[UUID]:
    """The accounts whose main calendar couldn't be read, or wasn't since the thread's last email."""
    return (
        select(CalendarRow.id)
        .outerjoin(CalendarSync, CalendarSync.calendar_id == CalendarRow.id)
        .where(CalendarRow.main)
        .where(
            or_(
                CalendarSync.last_read_at.is_(None),
                CalendarSync.problem.is_not(None),
                CalendarSync.last_read_at < MailMeeting.seen_at,
            )
        )
        .correlate(MailMeeting)
    )


def _due() -> Select[MailMeeting]:
    wrote_back = exists().where(
        EmailRow.connection_id == MailMeeting.connection_id,
        EmailRow.thread_id == MailMeeting.thread_id,
        EmailRow.sent,
        EmailRow.at > MailMeeting.seen_at,
    )
    answered = exists().where(Decision.id == MailMeeting.decision_id, Decision.state == DecisionState.ANSWERED)
    on = Connection.mail & Connection.granted.contains([Permission.MAIL_READ.value])
    return (
        select(MailMeeting)
        .join(Connection, Connection.id == MailMeeting.connection_id)
        .where(on)
        .where(
            or_(
                MailMeeting.state == "to_read",
                (MailMeeting.state == "proposed") & wrote_back,
                (MailMeeting.state == "asking") & answered,
                # An invitation may be there already: nothing is asked before the calendars say it isn't (D68)
                (MailMeeting.state == "settled") & ~_calendars_unread().exists(),
            )
        )
    )


async def accounts_with_meetings(session: AsyncSession) -> set[UUID]:
    return set((await session.execute(_due().with_only_columns(MailMeeting.connection_id).distinct())).scalars())


async def to_look_at(session: AsyncSession, connection_id: UUID) -> list[MailMeeting]:
    query = _due().where(MailMeeting.connection_id == connection_id).order_by(MailMeeting.seen_at, MailMeeting.id)
    return list((await session.execute(query.limit(MOST))).scalars())


async def is_calendar_known(session: AsyncSession, meeting_id: UUID) -> bool:
    query = select(MailMeeting.id).where(MailMeeting.id == meeting_id, ~_calendars_unread().exists())
    return (await session.execute(query)).first() is not None


async def last_seen(session: AsyncSession, meeting: MailMeeting, thread_at: datetime) -> datetime:
    """Up to which email of the thread it was looked at: one found since is still to come."""
    found = select(func.max(EmailRow.at)).where(
        EmailRow.connection_id == meeting.connection_id, EmailRow.thread_id == meeting.thread_id
    )
    known = (await session.execute(found.where(EmailRow.at <= thread_at))).scalar_one()
    return max(meeting.seen_at, known or meeting.seen_at)
