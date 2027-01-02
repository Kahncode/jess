"""The emails that wait for your answer, and whether mail is connected: nothing speaks of it when it isn't (features §10)."""

from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.mail_replies.kept import open_in
from jess.commands.mail_replies.offering import cards_of
from jess.commands.people.views import Channel
from jess.commands.routines.kinds import NoSettings, PartKind, PartRow, RowLink, register_part
from jess.commands.time_off.away import off_now
from jess.db.connection_models import Connection
from jess.db.mail_models import EmailRow
from jess.db.mail_sorting_models import MailCorrection, SortedEmail
from jess.db.people_models import ContactAddress

MOST = 3
# An older one is no longer today's
_WITHIN = timedelta(days=7)


async def mail_is_connected(session: AsyncSession) -> bool:
    query = select(Connection.id).where(Connection.mail, Connection.account_id.is_not(None))
    return (await session.execute(query.limit(1))).first() is not None


async def _to_answer(session: AsyncSession, since: datetime, of: ColumnElement[bool], most: int) -> list[EmailRow]:
    """The last one of each thread you didn't answer: from someone you know first, then whoever waits longest."""
    email, later = EmailRow, aliased(EmailRow)
    answered = select(later.id).where(
        later.connection_id == email.connection_id, later.thread_id == email.thread_id, later.sent, later.at > email.at
    )
    last = (
        select(email.id)
        .join(Connection, Connection.id == email.connection_id)
        .join(SortedEmail, SortedEmail.email_id == email.id)
        .outerjoin(MailCorrection, MailCorrection.email_id == email.id)
        .where(Connection.mail, Connection.account_id.is_not(None), ~email.sent, email.at > since)
        .where(SortedEmail.outcome == "sorted", or_(MailCorrection.matters.is_(True), SortedEmail.needs_you.is_(True)))
        .where(func.coalesce(MailCorrection.matters, True), SortedEmail.calls_for.contains(["reply"]))
        .where(~answered.exists(), of)
        .order_by(email.connection_id, email.thread_id, email.at.desc(), email.id.desc())
        .ext(distinct_on(email.connection_id, email.thread_id))
    )
    known = select(ContactAddress.id).where(
        func.lower(ContactAddress.address) == func.lower(email.sender),
        ContactAddress.channel == Channel.EMAIL,
        ContactAddress.claimed_by.is_(None),
        ContactAddress.person_id.is_not(None),
    )
    query = select(email).where(email.id.in_(last)).order_by(known.exists().desc(), email.at, email.id).limit(most)
    return list((await session.execute(query)).scalars())


async def to_answer(session: AsyncSession, _: NoSettings, now: datetime) -> list[PartRow]:
    on = Connection.space_id.not_in(await off_now(session, now))
    return await answer_rows(session, now - _WITHIN, on, MOST)


async def answer_rows(session: AsyncSession, since: datetime, of: ColumnElement[bool], most: int) -> list[PartRow]:
    """`of`: which accounts."""
    rows = []
    for email in await _to_answer(session, since, of, most):
        draft = await open_in(session, email.connection_id, email.thread_id)
        cards = await cards_of(session, draft, lock=False) if draft is not None else []
        link = RowLink(to="decision", id=str(cards[0].id)) if cards else RowLink(to="email", id=str(email.id))
        who = email.sender_name or email.sender or "Someone"
        # Its subject and its sender's name are someone else's words
        rows.append(
            PartRow(
                text=f"{who}: {email.subject}" if email.subject else who,
                untrusted=True,
                note="The reply is written" if cards else None,
                link=link,
            )
        )
    return rows


ANSWERS = register_part(
    PartKind(
        "brief.answers",
        "Messages to answer",
        NoSettings,
        to_answer,
        about="The most important ones, with the reply when it is written",
        counted=("message to answer", "messages to answer"),
    )
)
