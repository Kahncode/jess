"""
The check on a thread of emails (tech §3.3): someone else wrote in it.

It reads what the mailbox's reads kept, so an answer that came while Jess was down is found with the first of them. An
automatic answer isn't one. When it says the day they are back, the deadline moves to the morning after, never earlier.
"""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.conditions.mail_state import MAIL_REPLIED, ThreadState, thread_state
from jess.commands.conditions.registry import Check, Checked, register_check
from jess.commands.mail.threads import away_until, in_thread, is_unread, last_answer
from jess.db.connection_models import Connection
from jess.db.mail_models import EmailRow
from jess.db.reminder_models import Condition

# An automatic answer that just came is read by the next sorting
_LAST_LOOK = timedelta(minutes=10)


async def replied(session: AsyncSession, condition: Condition, saved: str | None, now: datetime) -> Checked:
    state = thread_state(saved)
    query = select(Connection.id).where(Connection.account_id == condition.account_id, Connection.mail)
    connection_id = (await session.execute(query)).scalar_one_or_none()
    if connection_id is None or condition.thread_id is None:
        return Checked(fire=False, state=saved)
    among = in_thread(connection_id, condition.thread_id)
    answer = await last_answer(session, among)
    if state is None:
        subject = select(EmailRow.subject).where(among).order_by(EmailRow.at).limit(1)
        said = (await session.execute(subject)).scalar_one_or_none() or ""
        return Checked(fire=False, state=ThreadState.of(said, answer).model_dump_json())
    if answer is not None and (state.answer_at is None or answer.at > state.answer_at):
        return Checked(fire=True, state=ThreadState.of(state.subject, answer).model_dump_json())
    return Checked(fire=False, state=saved, deadline=await _later(session, condition, connection_id, now))


async def _later(session: AsyncSession, condition: Condition, connection_id: UUID, now: datetime) -> datetime | None:
    if condition.deadline is None or condition.thread_id is None:
        return None
    among = in_thread(connection_id, condition.thread_id)
    back = await away_until(session, among, condition.created_at, await zone_or_utc(session))
    if back is not None and back > condition.deadline:
        return back
    # Just away, by an answer still to be read: it may say until when
    if condition.deadline <= now and await is_unread(session, among, condition.created_at):
        return now + _LAST_LOOK
    return None


register_check(Check(name=MAIL_REPLIED, interval=timedelta(minutes=1), run=replied))
