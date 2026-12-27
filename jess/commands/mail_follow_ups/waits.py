"""
The tasks that wait on someone (features §3, §13): the thread or the address they can be asked again at.

Found by code from what you wrote: an address, or a person you know with an address you confirmed. Otherwise nothing is
followed, and the task stays as it is.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.mail.threads import MORNING, last_answer
from jess.commands.mail_follow_ups.following import follow_address, follow_thread, unfollow
from jess.commands.mail_follow_ups.standing import answers_among
from jess.commands.people.views import Channel
from jess.commands.series.rules import comes_at
from jess.db.capture_models import CaptureThing
from jess.db.connection_models import Connection
from jess.db.item_models import Item, WaitingOn
from jess.db.mail_follow_models import MailFollow
from jess.db.mail_models import EmailRow
from jess.db.mail_sorting_models import SortedEmail
from jess.db.people_models import ContactAddress, ItemPerson, Person
from shared.sign_in_contract import Permission

_ADDRESS = re.compile(r"[^\s<>()@,;:\"']+@[^\s<>()@,;:\"']+\.[^\s<>()@,;:\"'.]+")


@dataclass(frozen=True)
class Waited:
    """An open wait, and where whoever it waits on can be asked again. With no thread, by an email of its own."""

    wait: WaitingOn
    connection_id: UUID
    thread_id: str | None
    address: str

    def among(self) -> ColumnElement[bool]:
        return answers_among(self.connection_id, self.thread_id, self.address)


async def follow_waits(session: AsyncSession) -> list[Waited]:
    """
    Every open wait is followed, and one that ended no more. All of them, where their follow-up is.

    Several may be on one thread, which is asked again as one: its row holds the next of them to chase.
    """
    query = select(MailFollow).order_by(MailFollow.id).with_for_update()
    rows = (await session.execute(query.execution_options(populate_existing=True))).scalars().all()
    waited = await _open_waits(session)
    zone = await zone_or_utc(session)
    settled = {(each.connection_id, each.thread_id): each.settled_for for each in rows}
    threads = defaultdict[tuple[UUID, str], list[Waited]](list)
    missing = {each.wait.id: each for each in waited if each.thread_id is None}
    for each in waited:
        if each.thread_id is not None:
            threads[each.connection_id, each.thread_id].append(each)
    for thread, there in threads.items():
        first = await _next(session, there, settled.get(thread), zone)
        missing[first.wait.id] = first
    begun = dict[UUID, Waited]()
    for row in rows:
        if row.wait_id is None:
            continue
        each = missing.get(row.wait_id)
        if each is None or not _is_at(row, each):
            await _let_go(session, row)
            continue
        del missing[row.wait_id]
        begun[row.wait_id] = replace(each, connection_id=row.connection_id, thread_id=row.thread_id)
    for each in missing.values():
        if each.thread_id is not None:
            values = {"wait_id": each.wait.id, "address": each.address}
            await follow_thread(session, each.connection_id, each.thread_id, **values)
        else:
            await follow_address(session, each.connection_id, each.address, each.wait.id)
    return [begun.get(each.wait.id, each) for each in waited]


async def waits_to_ask(session: AsyncSession, follow: MailFollow, until: datetime, zone: ZoneInfo) -> list[WaitingOn]:
    """Those its follow-up asks for: its own, and the others on its thread whose day came by then."""
    return [
        each.wait
        for each in await _open_waits(session)
        if each.wait.id == follow.wait_id
        or (
            each.thread_id is not None
            and (each.connection_id, each.thread_id) == (follow.connection_id, follow.thread_id)
            and comes_at(each.wait.chase_on, MORNING, zone) <= until
        )
    ]


async def _open_waits(session: AsyncSession) -> list[Waited]:
    query = select(WaitingOn, Item.space_id).join(Item, Item.id == WaitingOn.item_id)
    query = query.where(WaitingOn.closed_at.is_(None)).order_by(WaitingOn.id)
    found = (await session.execute(query)).all()
    return [each for wait, space_id in found if (each := await _asked_at(session, wait, space_id)) is not None]


async def _next(session: AsyncSession, waited: list[Waited], settled_for: datetime | None, zone: ZoneInfo) -> Waited:
    """Of those on one thread, the first to chase that wasn't answered, nor asked for already."""
    if len(waited) == 1:
        return waited[0]
    answer = await last_answer(session, waited[0].among())
    open_still = [each for each in waited if answer is None or each.wait.opened_at >= answer.at] or waited
    by_day = sorted(open_still, key=lambda each: (each.wait.chase_on, each.wait.id))
    if settled_for is None:
        return by_day[0]
    new = (e for e in by_day if max(e.wait.opened_at, comes_at(e.wait.chase_on, MORNING, zone)) > settled_for)
    return next(new, by_day[-1])


def _is_at(follow: MailFollow, waited: Waited) -> bool:
    """A follow-up to an address begins a thread, which stays its own."""
    same = (follow.connection_id, follow.thread_id) == (waited.connection_id, waited.thread_id)
    return follow.address == waited.address and (waited.thread_id is None or same)


async def _let_go(session: AsyncSession, follow: MailFollow) -> None:
    if follow.thread_id is None:
        await unfollow(session, [follow.id])
        return
    kept = update(MailFollow).where(MailFollow.id == follow.id)
    await session.execute(kept.values(wait_id=None, address=None))


async def _asked_at(session: AsyncSession, wait: WaitingOn, space_id: UUID) -> Waited | None:
    if not (addresses := await _addresses(session, wait)):
        return None
    if (thread := await _thread(session, wait.item_id, addresses)) is not None:
        return Waited(wait, *thread, addresses[0])
    account = await _account(session, space_id)
    return Waited(wait, account, None, addresses[0]) if account is not None else None


async def _addresses(session: AsyncSession, wait: WaitingOn) -> list[str]:
    """Theirs, the one they wrote from last first."""
    if (said := _ADDRESS.search(wait.who)) is not None:
        return [said.group().lower()]
    named = select(Person.id).where(func.lower(Person.name) == wait.who.lower())
    people = list((await session.execute(named)).scalars())
    if not people:
        first = func.lower(func.split_part(Person.name, " ", 1)) == wait.who.lower()
        of_item = select(Person.id).join(ItemPerson, ItemPerson.person_id == Person.id)
        people = list((await session.execute(of_item.where(ItemPerson.item_id == wait.item_id, first))).scalars())
    if len(people) != 1:
        return []
    address = func.lower(ContactAddress.address)
    last = select(func.max(EmailRow.at)).where(func.lower(EmailRow.sender) == address).scalar_subquery()
    query = select(address).where(
        ContactAddress.person_id == people[0],
        ContactAddress.channel == Channel.EMAIL,
        ContactAddress.claimed_by.is_(None),
    )
    return list((await session.execute(query.order_by(last.desc().nulls_last(), ContactAddress.id))).scalars())


async def _thread(session: AsyncSession, item_id: UUID, addresses: list[str]) -> tuple[UUID, str] | None:
    """The last thread the task came from, if they are in it."""
    query = (
        select(EmailRow.connection_id, EmailRow.thread_id)
        .join(SortedEmail, SortedEmail.email_id == EmailRow.id)
        .join(CaptureThing, CaptureThing.capture_id == SortedEmail.capture_id)
        .join(Connection, Connection.id == EmailRow.connection_id)
        .where(CaptureThing.item_id == item_id, Connection.mail, func.lower(EmailRow.sender).in_(addresses))
    )
    row = (await session.execute(query.order_by(EmailRow.at.desc()).limit(1))).one_or_none()
    return (row[0], row[1]) if row else None


async def _account(session: AsyncSession, space_id: UUID) -> UUID | None:
    """The one of the task's space, or the only one there is."""
    writes = Connection.mail, Connection.granted.contains([Permission.MAIL_DRAFTS.value])
    rows = (await session.execute(select(Connection.id, Connection.space_id).where(*writes))).all()
    of_space = [each.id for each in rows if each.space_id == space_id]
    found = of_space or [each.id for each in rows]
    return found[0] if len(found) == 1 else None
