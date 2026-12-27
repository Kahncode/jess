"""Where a thread stands (features §13), from the headers Jess keeps: your last email in it, and who answered since."""

from datetime import date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.series.rules import comes_at
from jess.db.mail_models import EmailRow
from jess.db.mail_sorting_models import SortedEmail

MORNING = time(9)
# Someone who says they are back later than this is waited for no longer than usual
_LONGEST_AWAY = timedelta(days=60)
# An automatic answer is read by the next sorting: after this, it is no longer waited for
_READ_BY = timedelta(hours=1)


def in_thread(connection_id: UUID, thread_id: str) -> ColumnElement[bool]:
    return (EmailRow.connection_id == connection_id) & (EmailRow.thread_id == thread_id)


async def last_sent(session: AsyncSession, connection_id: UUID, thread_id: str) -> EmailRow | None:
    query = select(EmailRow).where(in_thread(connection_id, thread_id), EmailRow.sent)
    query = query.order_by(EmailRow.at.desc(), EmailRow.id.desc()).limit(1)
    return (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()


async def last_answer(
    session: AsyncSession, among: ColumnElement[bool], since: datetime | None = None
) -> EmailRow | None:
    """The last email of someone else. A machine's, or one that says they are away, is no answer."""
    query = select(EmailRow).where(among, ~EmailRow.sent, ~EmailRow.automatic)
    if since is not None:
        query = query.where(EmailRow.at > since)
    return (await session.execute(query.order_by(EmailRow.at.desc(), EmailRow.id.desc()).limit(1))).scalar_one_or_none()


async def away_until(
    session: AsyncSession, among: ColumnElement[bool], since: datetime | None, zone: ZoneInfo
) -> datetime | None:
    """The morning after the day they are back, as their automatic answers since then say."""
    query = select(EmailRow.at, SortedEmail.back_on).join(SortedEmail, SortedEmail.email_id == EmailRow.id)
    query = query.where(among, ~EmailRow.sent, EmailRow.automatic, SortedEmail.back_on.is_not(None))
    if since is not None:
        query = query.where(EmailRow.at > since)
    days = [on for at, on in (await session.execute(query)).all() if on and on <= at.date() + _LONGEST_AWAY]
    return _morning_after(max(days), zone) if days else None


async def is_unread(session: AsyncSession, among: ColumnElement[bool], since: datetime) -> bool:
    """An automatic answer just came, which may say when they are back: it is still to be read."""
    query = (
        select(EmailRow.id)
        .outerjoin(SortedEmail, SortedEmail.email_id == EmailRow.id)
        .where(among, ~EmailRow.sent, EmailRow.automatic, EmailRow.at > since, SortedEmail.email_id.is_(None))
        .where(EmailRow.created_at > func.now() - _READ_BY)
    )
    return (await session.execute(query.limit(1))).first() is not None


def _morning_after(day: date, zone: ZoneInfo) -> datetime:
    return comes_at(day + timedelta(days=1), MORNING, zone)
