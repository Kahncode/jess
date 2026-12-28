"""What sits beside the card of a meeting agreed by email (features §14): the email that settled it, and what was checked."""

from datetime import timedelta
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.busy import BusyRefused, copied_busy_time
from jess.commands.decisions.message import MeetingChecked
from jess.commands.series.engine import NoTimeZoneError
from jess.db.calendar_models import CalendarEventRow, CalendarSync
from jess.db.connection_models import CalendarRow
from jess.db.mail_meeting_models import MailMeeting
from jess.db.mail_models import EmailRow
from jess.providers.events import Period


async def email_agreed_in(session: AsyncSession, card_id: UUID) -> UUID | None:
    """The last email of the thread that agreed the meeting the card is for. None: it is for none."""
    query = (
        select(EmailRow.id)
        .join(
            MailMeeting,
            (MailMeeting.connection_id == EmailRow.connection_id) & (MailMeeting.thread_id == EmailRow.thread_id),
        )
        # One that came since is looked at by the next run
        .where(MailMeeting.decision_id == card_id, EmailRow.at <= MailMeeting.seen_at)
        .order_by(EmailRow.at.desc(), EmailRow.id.desc())
        .limit(1)
    )
    return (await session.execute(query)).scalar_one_or_none()


async def meeting_checked(session: AsyncSession, card_id: UUID) -> MeetingChecked | None:
    """None: the card is for no meeting agreed by email."""
    query = select(MailMeeting).where(MailMeeting.decision_id == card_id)
    meeting = (await session.execute(query)).scalar_one_or_none()
    if meeting is None or meeting.starts_at is None or meeting.ends_at is None:
        return None
    period = Period(starts_at=meeting.starts_at, ends_at=meeting.ends_at)
    minutes = (meeting.ends_at - meeting.starts_at) // timedelta(minutes=1)
    return MeetingChecked(free=await _is_free(session, period), minutes=minutes, length_from=meeting.length_from)


async def _is_free(session: AsyncSession, period: Period) -> bool | None:
    """From the copy of every calendar, but for what Jess planned, which moves. None unless all of them are read."""
    sync = CalendarSync
    is_read = exists().where(sync.calendar_id == CalendarRow.id, sync.last_read_at.is_not(None), sync.problem.is_(None))
    if (await session.execute(select(CalendarRow.id).where(~is_read).limit(1))).first() is not None:
        return None
    try:
        busy = await copied_busy_time(session, period)
    except NoTimeZoneError:
        return None
    if isinstance(busy, BusyRefused):
        return None
    taken = {each for one in busy.ranges for each in one.event_ids}
    others = exists().where(CalendarEventRow.id.in_(taken), ~CalendarEventRow.made_by_jess)
    return not (await session.execute(select(others))).scalar_one()
