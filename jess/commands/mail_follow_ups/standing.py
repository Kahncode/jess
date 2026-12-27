"""
How long someone has been waited for (features §13), worked out each time from the emails, the tasks and the pauses.

Nothing is counted down: after an outage, a pause or an undo, the same tables say the same thing.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.effects.emails import ThreadRef
from jess.commands.effects.threads import linked_to
from jess.commands.items.common import Status
from jess.commands.mail.threads import MORNING, away_until, in_thread, is_unread, last_answer, last_sent
from jess.commands.pauses import is_paused
from jess.commands.people.answering import usually_answers_in
from jess.commands.people.views import Channel
from jess.commands.series.rules import comes_at
from jess.db.connection_models import Connection
from jess.db.item_models import Item, WaitingOn
from jess.db.mail_follow_models import MailFollow
from jess.db.mail_models import EmailRow
from jess.db.models import Space
from jess.db.people_models import ContactAddress

A_WEEK = timedelta(days=7)
# However fast someone usually is
_SHORTEST = timedelta(days=1)


class Stands(StrEnum):
    WAITING = "waiting"
    # Asked again already, or you said what to do with it: until you write again, or the time you said
    SETTLED = "settled"
    ANSWERED = "answered"
    # Paused, on its task or with its space
    HELD = "held"
    # Its task was dropped
    DROPPED = "dropped"
    # Nothing follows it any more
    OVER = "over"
    # Whether your last email asks for something isn't known yet
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Standing:
    stands: Stands
    # Since when an answer is waited for, and until when before Jess asks again
    since: datetime | None = None
    due: datetime | None = None
    # Your last email in the thread
    sent: EmailRow | None = None
    wait: WaitingOn | None = None
    item: Item | None = None


def among(follow: MailFollow) -> ColumnElement[bool]:
    """The emails an answer may be among: the thread's, and those of whoever a task waits on, in any thread."""
    address = follow.address if follow.wait_id is not None else None
    return answers_among(follow.connection_id, follow.thread_id, address)


def answers_among(connection_id: UUID, thread_id: str | None, address: str | None) -> ColumnElement[bool]:
    parts: list[ColumnElement[bool]] = []
    if thread_id is not None:
        parts.append(in_thread(connection_id, thread_id))
    if address is not None:
        parts.append(func.lower(EmailRow.sender) == address)
    return or_(*parts)


async def open_wait(session: AsyncSession, follow: MailFollow) -> tuple[WaitingOn | None, Item | None]:
    if follow.wait_id is None:
        return None, None
    query = select(WaitingOn, Item).join(Item, Item.id == WaitingOn.item_id)
    query = query.where(WaitingOn.id == follow.wait_id, WaitingOn.closed_at.is_(None))
    row = (await session.execute(query.execution_options(populate_existing=True))).one_or_none()
    return (row[0], row[1]) if row else (None, None)


async def standing(session: AsyncSession, follow: MailFollow, zone: ZoneInfo) -> Standing:
    wait, item = await open_wait(session, follow)
    sent = await last_sent(session, follow.connection_id, follow.thread_id) if follow.thread_id else None
    asks = sent is not None and sent.asks
    if wait is None and follow.label is None and not asks:
        unknown = sent is not None and sent.asks is None
        return Standing(Stands.UNKNOWN if unknown else Stands.OVER, sent=sent)
    since = await _since(session, follow, wait, sent)
    if since is None:
        return Standing(Stands.ANSWERED, sent=sent)
    found = {"since": since, "sent": sent, "wait": wait, "item": item}
    if await last_answer(session, among(follow), since) is not None:
        return Standing(Stands.ANSWERED, **found)
    if (held := await _held(session, follow, item)) is not None:
        return Standing(held, **found)
    due, said = await _due(session, follow, since, sent, wait, zone)
    # Asked again already, unless you named a time after that
    settled = follow.settled_for is not None and since <= follow.settled_for
    if settled and (said is None or follow.settled_for is None or said <= follow.settled_for):
        return Standing(Stands.SETTLED, due=due, **found)
    return Standing(Stands.WAITING, due=due, **found)


async def _since(
    session: AsyncSession, follow: MailFollow, wait: WaitingOn | None, sent: EmailRow | None
) -> datetime | None:
    """Your last email. A label put on a thread, or a wait set, after the last answer is a wait of its own."""
    starts = [sent.at] if sent is not None else []
    if wait is not None:
        starts.append(wait.opened_at)
    if follow.label is not None and follow.labelled_at is not None and follow.thread_id is not None:
        answer = await last_answer(session, in_thread(follow.connection_id, follow.thread_id))
        if sent is None or (answer is not None and sent.at < answer.at <= follow.labelled_at):
            starts.append(follow.labelled_at)
    return max(starts, default=None)


async def _due(  # noqa: PLR0913, PLR0917 - what decides it
    session: AsyncSession,
    follow: MailFollow,
    since: datetime,
    sent: EmailRow | None,
    wait: WaitingOn | None,
    zone: ZoneInfo,
) -> tuple[datetime, datetime | None]:
    """And the time you named, if you did: the day to chase of a task, or "Wait a week"."""
    named = comes_at(wait.chase_on, MORNING, zone) if wait is not None else None
    # Said of an email you wrote since, it says nothing of this one
    if follow.snoozed_until is not None and since <= follow.snoozed_until - A_WEEK:
        named = max(named, follow.snoozed_until) if named else follow.snoozed_until
    due = named
    if due is None or (wait is not None and sent is not None and sent.at > wait.opened_at):
        usual = since + await patience(session, _asked(follow, sent))
        due = max(due, usual) if due else usual
    back = await away_until(session, among(follow), since, zone)
    return (max(due, back) if back else due), named


def _asked(follow: MailFollow, sent: EmailRow | None) -> list[str]:
    if follow.address is not None:
        return [follow.address]
    return [each.lower() for each in sent.to_addresses] if sent else []


async def patience(session: AsyncSession, addresses: list[str]) -> timedelta:
    """As long as whoever is slowest of them usually takes; a week when that isn't known."""
    query = select(ContactAddress.person_id).where(
        func.lower(ContactAddress.address).in_(addresses),
        ContactAddress.channel == Channel.EMAIL,
        ContactAddress.claimed_by.is_(None),
        ContactAddress.person_id.is_not(None),
    )
    people = [each for each in (await session.execute(query.distinct())).scalars() if each is not None]
    usual = [wait for each in people if (wait := await usually_answers_in(session, each)) is not None]
    return max(*usual, _SHORTEST) if usual else A_WEEK


async def is_read(session: AsyncSession, follow: MailFollow, since: datetime) -> bool:
    """False: an automatic answer just came, which the next sorting reads. It may say until when they are away."""
    return not await is_unread(session, among(follow), since)


async def _held(session: AsyncSession, follow: MailFollow, waits: Item | None) -> Stands | None:
    query = select(Space).join(Connection, Connection.space_id == Space.id).where(Connection.id == follow.connection_id)
    spaces = list((await session.execute(query)).scalars())
    items = [waits] if waits is not None else []
    if follow.thread_id is not None:
        linked = await linked_to(session, ThreadRef(connection_id=follow.connection_id, thread_id=follow.thread_id))
        items += (await session.execute(select(Item).where(Item.id.in_(linked.items)))).scalars()
    if items:
        of_items = select(Space).where(Space.id.in_({each.space_id for each in items}))
        spaces += (await session.execute(of_items)).scalars()
    if items and all(each.status == Status.DROPPED for each in items):
        return Stands.DROPPED
    if any(is_paused(each.paused, each.paused_until) for each in spaces) or any(each.jess_paused for each in items):
        return Stands.HELD
    return None


@dataclass(frozen=True)
class Managed:
    """The threads you handed to Jess with "Jess: manage", and those of them where it does nothing for now."""

    threads: frozenset[str]
    held: frozenset[str]


async def managed_in(session: AsyncSession, connection_id: UUID) -> Managed:
    query = select(MailFollow).where(MailFollow.connection_id == connection_id, MailFollow.label == "manage")
    found = {each.thread_id: each for each in (await session.execute(query)).scalars() if each.thread_id is not None}
    held = [
        thread_id
        for thread_id, each in found.items()
        if await _held(session, each, (await open_wait(session, each))[1]) is not None
    ]
    return Managed(frozenset(found), frozenset(held))
