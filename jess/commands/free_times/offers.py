"""
The times offered to someone (features §14), until they answer: they hold nothing, so another event may take one.

Looked at after each sync. An email from one of them since, or an event with them, is their answer, and ends the offer.
Otherwise the first of its times that an event of yours takes is told with one card, once for the offer.
"""

import uuid
from collections.abc import Collection, Sequence
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.busy import BusyRange
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionView
from jess.commands.layer import Actor, Command, execute
from jess.commands.planning.result import RefusedError
from jess.commands.planning.taken import taken_time
from jess.commands.runs.cards import as_markdown, when
from jess.commands.scheduling import spans
from jess.commands.series.engine import NoTimeZoneError
from jess.db.calendar_models import CalendarEventRow
from jess.db.mail_models import EmailRow
from jess.db.offered_time_models import OfferedTimes
from jess.db.people_models import ContactAddress, Person
from jess.db.user import require_user

_NAME = 40


class OfferedTimeTaken(DecisionKind):
    """It only tells: neither answer changes anything."""

    name = "meetings.time_taken"
    template = Template.CHOOSE

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:  # noqa: ARG002
        return None


register_kind(OfferedTimeTaken())


async def note_offer(
    session: AsyncSession, person_ids: Collection[UUID], times: Sequence[spans.Span], now: datetime
) -> None:
    """In the place of what the same people were offered before."""
    people = sorted(set(person_ids))
    await _end(session, OfferedTimes.person_ids == people, "replaced")
    values = {"person_ids": people, "starts_at": [each.starts_at for each in times], "offered_at": now}
    minutes = (times[0].ends_at - times[0].starts_at) // timedelta(minutes=1)
    new = insert(OfferedTimes).values(id=uuid.uuid7(), user_id=await require_user(session), minutes=minutes, **values)
    await session.execute(new)


async def _end(session: AsyncSession, which: Any, outcome: str) -> None:  # noqa: ANN401 - a condition
    await session.execute(update(OfferedTimes).where(which, OfferedTimes.outcome.is_(None)).values(outcome=outcome))


async def follow_offers(session: AsyncSession, now: datetime) -> None:
    query = select(OfferedTimes).where(OfferedTimes.outcome.is_(None)).order_by(OfferedTimes.id)
    rows = (await session.execute(query.execution_options(populate_existing=True))).scalars().all()
    for row in rows:
        to_come = [each for each in _times(row) if each.starts_at > now]
        if not to_come:
            await _end(session, OfferedTimes.id == row.id, "past")
        elif await _answered(session, row):
            await _end(session, OfferedTimes.id == row.id, "answered")
        elif taken := await _taken(session, to_come):
            await _end(session, OfferedTimes.id == row.id, "taken")
            await _tell(session, row, taken, last=max(each.starts_at for each in to_come))


def _times(row: OfferedTimes) -> list[spans.Span]:
    return [spans.Span(each, each + timedelta(minutes=row.minutes)) for each in row.starts_at]


async def _answered(session: AsyncSession, row: OfferedTimes) -> bool:
    """By one of the addresses you know of them. Someone's who has none can't be seen."""
    known = select(func.lower(ContactAddress.address)).where(
        ContactAddress.person_id.in_(row.person_ids),
        ContactAddress.channel == "email",
        ContactAddress.claimed_by.is_(None),
    )
    if not (theirs := set((await session.execute(known)).scalars())):
        return False
    email, event = EmailRow, CalendarEventRow
    wrote = select(email.id).where(
        email.at > row.offered_at, ~email.sent, ~email.automatic, func.lower(email.sender).in_(theirs)
    )
    if (await session.execute(wrote.limit(1))).first() is not None:
        return True
    # One they are invited to, new since, or at one of these times
    with_guests = select(event.guests, event.created_at, event.starts_at, event.ends_at)
    with_guests = with_guests.where(
        func.cardinality(event.guests) > 0, event.ends_at > row.offered_at, event.starts_at.is_not(None)
    )
    for guests, found_at, starts_at, ends_at in await session.execute(with_guests):
        assert starts_at is not None and ends_at is not None  # noqa: S101, PT018 - the query's
        there = any(each.starts_at < ends_at and starts_at < each.ends_at for each in _times(row))
        if (there or found_at > row.created_at) and theirs.intersection(each.lower() for each in guests):
            return True
    return False


async def _taken(session: AsyncSession, times: Sequence[spans.Span]) -> spans.Span | None:
    """
    The first of them that an event of yours is on now. A block of a task isn't: a replan moves it.

    While your calendars don't say, nothing is told: the next sync looks again.
    """
    try:
        busy: list[BusyRange] = await taken_time(
            session, min(each.starts_at for each in times), max(each.ends_at for each in times)
        )
    except RefusedError, NoTimeZoneError:
        return None
    on = [
        each for each in sorted(times) if any(b.starts_at < each.ends_at and each.starts_at < b.ends_at for b in busy)
    ]
    return on[0] if on else None


async def _tell(session: AsyncSession, row: OfferedTimes, taken: spans.Span, last: datetime) -> None:
    query = select(Person.name).where(Person.id.in_(row.person_ids)).order_by(Person.name).limit(2)
    names = list((await session.execute(query)).scalars())
    who = names[0][:_NAME] if len(names) == 1 else "them" if names else "someone"
    line = (
        "Something else is there now. They haven't answered yet, so you may want to tell them, or offer another time."
    )
    card = RaiseDecision(
        kind=OfferedTimeTaken.name,
        matter_key=f"meetings.offered:{row.id}",
        payload=ChoosePayload(
            title=f"{await when(session, taken.starts_at)}, offered to {who}, is taken",
            line=as_markdown(line),
            options=[Option(key="tell_them", label="I'll tell them"), Option(key="leave", label="Leave it")],
        ),
        decide_by=taken.starts_at,
        expires_at=last,
    )
    await execute(session, card, actor=Actor.JESS)
