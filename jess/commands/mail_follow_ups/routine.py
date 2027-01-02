"""
"Following up on emails" (tech §3.1): every 15 minutes, what you sent is looked at, and what waited long enough asked again.

With nothing to do it is skipped, and no model is called. What came due while Jess was down is taken up once by the
first time after, which waits for the mailbox to be read.
"""

from datetime import datetime, timedelta

from sqlalchemy import exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.backups.first import try_first
from jess.commands.decisions.views import database_now
from jess.commands.mail_follow_ups.asking import NAME, accounts_to_ask, note_follow_ups, start_asking
from jess.commands.mail_follow_ups.chasing import start_chasing
from jess.commands.mail_follow_ups.keeping import bring_up_to_date, is_writing
from jess.commands.mail_follow_ups.standing import Standing, Stands, is_read, managed_in
from jess.commands.mail_follow_ups.waits import follow_waits
from jess.commands.mail_replies.kept import open_in
from jess.commands.mail_replies.replies import begin
from jess.commands.models.places import NEEDS_PLACE
from jess.commands.runs.registry import Outcome, Routine, RunResult, Source, register_routine
from jess.db.calendar_reads import FRESH
from jess.db.connection_models import Connection
from jess.db.mail_follow_models import MailFollow
from jess.db.mail_models import EmailRow, Mailbox
from jess.db.mail_sorting_models import SortedEmail

_EVERY = timedelta(minutes=15)


async def _marker(session: AsyncSession) -> str | None:
    """Unchanged while there is nothing to do: the run is then skipped."""
    now = await database_now(session)
    if await accounts_to_ask(session, now):
        return None
    await follow_waits(session)
    found = await bring_up_to_date(session)
    return None if await _to_chase(session, found, now) or await _to_answer(session, found) else "nothing"


async def _script(session: AsyncSession) -> Outcome:
    now = await database_now(session)
    await note_follow_ups(session, now)
    asking = [each for each in sorted(await accounts_to_ask(session, now)) if await start_asking(session, each)]
    await follow_waits(session)
    found = await bring_up_to_date(session)
    chasing = [each for each in await _to_chase(session, found, now) if await start_chasing(session, each)]
    answers = await _to_answer(session, found)
    for each in answers:
        await begin(session, each.id)
        await session.execute(update(SortedEmail).where(SortedEmail.email_id == each.id).values(reply_asked_at=now))
    if not (asking or chasing or answers):
        return Outcome(result=RunResult.SILENT, output="Nobody to ask again")
    said = f"Writing {len(chasing)} follow-ups and {len(answers)} replies"
    return Outcome(result=RunResult.PROGRESS, output=said if chasing or answers else "Looking at what you sent")


async def _to_chase(session: AsyncSession, found: list[tuple[MailFollow, Standing]], now: datetime) -> list[MailFollow]:
    due: list[MailFollow] = []
    for follow, stands in found:
        if stands.stands is not Stands.WAITING or stands.due is None or stands.since is None or stands.due > now:
            continue
        # An answer may be in a mailbox that wasn't read lately
        if (
            await _is_fresh(session, follow, now)
            and await is_read(session, follow, stands.since)
            and not await is_writing(session, follow)
            and not (follow.thread_id and await open_in(session, follow.connection_id, follow.thread_id))
        ):
            due.append(follow)
    return due


async def _is_fresh(session: AsyncSession, follow: MailFollow, now: datetime) -> bool:
    query = select(Mailbox.connection_id).join(Connection, Connection.id == Mailbox.connection_id)
    query = query.where(Mailbox.connection_id == follow.connection_id, Connection.mail, Connection.problem.is_(None))
    query = query.where(Mailbox.problem.is_(None), Mailbox.complete_at >= now - FRESH)
    return (await session.execute(query)).first() is not None


async def _to_answer(session: AsyncSession, found: list[tuple[MailFollow, Standing]]) -> list[EmailRow]:
    """In a thread Jess manages, the last email when it waits for your answer, however old it is."""
    emails = list[EmailRow]()
    for follow, _ in found:
        if follow.label != "manage" or follow.thread_id in (await managed_in(session, follow.connection_id)).held:
            continue
        last = select(EmailRow).where(EmailRow.connection_id == follow.connection_id)
        last = last.where(EmailRow.thread_id == follow.thread_id, ~EmailRow.automatic)
        email = (await session.execute(last.order_by(EmailRow.at.desc(), EmailRow.id.desc()).limit(1))).scalar()
        if email is None or email.sent:
            continue
        waits = SortedEmail.calls_for.contains(["reply"]) & SortedEmail.reply_run_id.is_(None)
        if (await session.execute(select(exists().where(SortedEmail.email_id == email.id, waits)))).scalar_one():
            emails.append(email)
    return emails


ROUTINE = register_routine(
    Routine(
        name=NAME,
        label="following up on emails",
        script=_script,
        next_time=lambda after: after + _EVERY,
        needs=(NEEDS_PLACE,),
        sources=(Source(name="mail_to_follow", marker=_marker),),
        calls_model=True,
    )
)


async def turn_on(session: AsyncSession, now: datetime) -> None:
    """Once a mailbox was read whole, with nobody asking for it. Turned off afterwards, it stays off."""
    if (await session.execute(select(Mailbox.connection_id).where(Mailbox.complete_at.is_not(None)).limit(1))).first():
        await try_first(session, ROUTINE, now)
