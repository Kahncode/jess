"""
The daily card, while the sorting learns (D144): the day's emails in two groups, to correct with a tap.

It comes at the end of the day, for a day with mail. It stops once the last five had nothing to correct, or when you
say "Stop asking". Whether it stopped is read from the cards themselves: undoing "Stop asking" starts it again.
"""

from datetime import date, datetime, time, timedelta
from typing import Any, override
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.day_email import DayEmail, Learned, MailDayBeside
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionView, get_decision
from jess.commands.layer import Actor, Command, execute
from jess.commands.zones import zone_or_utc
from jess.db.decision_models import Decision
from jess.db.mail_models import EmailRow
from jess.db.mail_sorting_models import MailCorrection, SortedEmail

KIND = "mail.day"
_STOP = "stop"
_EVENING = time(17)
_DAY = timedelta(days=1)
# Days in a row with nothing to correct
ENOUGH_DAYS = 5
_MOST_EMAILS = 300
# Of your corrections, looked at and shown
_LATEST, _LEARNED = 50, 5


async def last_evening(session: AsyncSession, now: datetime) -> datetime:
    """The latest end of a day, where you are."""
    zone = await zone_or_utc(session)
    today = datetime.combine(now.astimezone(zone).date(), _EVENING, zone)
    return today if today <= now else datetime.combine(today.date() - _DAY, _EVENING, zone)


async def _days_mail(session: AsyncSession, evening: datetime) -> list[tuple[EmailRow, bool]]:
    """The emails that came in the day until then, each with whether it needs you, as Jess sorted it."""
    query = select(EmailRow, SortedEmail.needs_you).join(SortedEmail, SortedEmail.email_id == EmailRow.id)
    query = query.where(SortedEmail.outcome == "sorted", EmailRow.at > evening - _DAY, EmailRow.at <= evening)
    rows = await session.execute(query.order_by(EmailRow.at.desc(), EmailRow.id).limit(_MOST_EMAILS))
    return [(email, bool(needs_you)) for email, needs_you in rows]


async def is_learning(session: AsyncSession) -> bool:
    """Until you said stop, or enough days in a row had nothing to correct."""
    query = select(Decision).where(Decision.kind == KIND).order_by(Decision.created_at.desc(), Decision.id.desc())
    stopped = query.where(Decision.answer["option"].astext == _STOP).limit(1)
    if (await session.execute(stopped)).first() is not None:
        return False
    last = list((await session.execute(query.limit(ENOUGH_DAYS))).scalars())
    return len(last) < ENOUGH_DAYS or any([await _was_corrected(session, card) for card in last])


async def _was_corrected(session: AsyncSession, card: Decision) -> bool:
    """While the card was the last one. A correction made later, in the list, starts no card again."""
    ids = [UUID(each) for each in (card.about or {})["emails"]]
    until = MailCorrection.created_at <= card.created_at + _DAY
    return (
        await session.execute(select(MailCorrection.id).where(MailCorrection.email_id.in_(ids), until))
    ).first() is not None


def _key(day: date) -> str:
    return f"{KIND}:{day}"


async def is_day_due(session: AsyncSession, now: datetime) -> bool:
    evening = await last_evening(session, now)
    there = select(Decision.id).where(Decision.matter_key == _key(evening.date())).limit(1)
    if now - evening >= _DAY / 2 or (await session.execute(there)).first() is not None:
        return False
    return bool(await _days_mail(session, evening)) and await is_learning(session)


async def ask_about_the_day(session: AsyncSession, now: datetime) -> None:
    """Raise the day's card. The last one, if you left it, ends as this one comes."""
    evening = await last_evening(session, now)
    emails = await _days_mail(session, evening)
    need = sum(needs_you for _, needs_you in emails)
    rest = len(emails) - need
    payload = ChoosePayload(
        title="Did I sort today's mail right?",
        line=f"{need} for you, {rest} not. Tell me which I got wrong.",
        options=[Option(key="right", label="All right"), Option(key=_STOP, label="Stop asking")],
    )
    command = RaiseDecision(
        kind=KIND,
        matter_key=_key(evening.date()),
        payload=payload,
        expires_at=evening + _DAY,
        about={"emails": [str(email.id) for email, _ in emails]},
    )
    await execute(session, command, actor=Actor.JESS)


async def _learned(session: AsyncSession) -> list[Learned]:
    """Your latest word on each sender, for the last few of them."""
    query = select(MailCorrection).order_by(MailCorrection.id.desc()).limit(_LATEST)
    latest: dict[str, Learned] = {}
    for row in (await session.execute(query)).scalars():
        who = row.sender_name or row.sender or "Nobody named"
        latest.setdefault((row.sender or who).casefold(), Learned(sender=who, matters=row.matters, at=row.created_at))
    return list(latest.values())[:_LEARNED]


class MailDay(DecisionKind):
    """Each email is corrected on its own (`mail.correct`): the answer only says that you looked, or had enough."""

    name = KIND
    own_times = ("expires_at",)
    template = Template.CHOOSE
    undated = "It only helps the sorting learn, and goes when the next one comes"

    @override
    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        return None

    @override
    async def beside(self, session: AsyncSession, card: DecisionView) -> MailDayBeside:
        ids = [UUID(each) for each in ((await get_decision(session, card.id)).about or {})["emails"]]
        query = (
            select(EmailRow, SortedEmail, MailCorrection.matters)
            .join(SortedEmail, SortedEmail.email_id == EmailRow.id)
            .outerjoin(MailCorrection, MailCorrection.email_id == EmailRow.id)
            .where(EmailRow.id.in_(ids))
        )
        groups: dict[bool, list[DayEmail]] = {True: [], False: []}
        for email, made, matters in await session.execute(query.order_by(EmailRow.at.desc(), EmailRow.id)):
            of_email = {name: getattr(email, name) for name in ("id", "sender", "sender_name", "subject", "at")}
            shown = DayEmail(**of_email, calls_for=made.calls_for, corrected=matters)
            groups[bool(made.needs_you if matters is None else matters)].append(shown)
        return MailDayBeside(needs_you=groups[True], rest=groups[False], learned=await _learned(session))


register_kind(MailDay())
