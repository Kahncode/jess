"""
The tasks that wait on someone (features §3, §13): the thread or the address they can be asked again at.

Found by code from what you wrote: an address, or a person you know with an address you confirmed. Otherwise nothing is
followed, and the task stays as it is.
"""

import re
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.mail_follow_ups.following import follow_address, follow_thread, unfollow
from jess.commands.people.views import Channel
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
class _Asked:
    connection_id: UUID
    thread_id: str | None
    address: str | None


async def follow_waits(session: AsyncSession) -> None:
    """Every open wait has its row, and one that ended none."""
    waits = select(WaitingOn, Item.space_id).join(Item, Item.id == WaitingOn.item_id)
    found = (await session.execute(waits.where(WaitingOn.closed_at.is_(None)).order_by(WaitingOn.id))).all()
    query = select(MailFollow).where(MailFollow.wait_id.is_not(None)).with_for_update()
    there = {each.wait_id: each for each in (await session.execute(query)).scalars()}
    open_ids = {wait.id for wait, _ in found}
    for wait_id, follow in there.items():
        if wait_id not in open_ids:
            await _let_go(session, follow)
    for wait, space_id in found:
        asked, follow = await _asked_at(session, wait, space_id), there.get(wait.id)
        if follow is not None and asked is not None and _is_at(follow, asked):
            continue
        if follow is not None:
            await _let_go(session, follow)
        if asked is None:
            continue
        if asked.thread_id is not None:
            values = {"wait_id": wait.id, "address": asked.address}
            await follow_thread(session, asked.connection_id, asked.thread_id, **values)
        elif asked.address is not None:
            await follow_address(session, asked.connection_id, asked.address, wait.id)


def _is_at(follow: MailFollow, asked: _Asked) -> bool:
    """A follow-up to an address begins a thread, which stays its own."""
    same = (follow.connection_id, follow.thread_id) == (asked.connection_id, asked.thread_id)
    return follow.address == asked.address and (asked.thread_id is None or same)


async def _let_go(session: AsyncSession, follow: MailFollow) -> None:
    if follow.thread_id is None:
        await unfollow(session, [follow.id])
        return
    kept = update(MailFollow).where(MailFollow.id == follow.id)
    await session.execute(kept.values(wait_id=None, address=None))


async def _asked_at(session: AsyncSession, wait: WaitingOn, space_id: UUID) -> _Asked | None:
    addresses = await _addresses(session, wait)
    if (thread := await _thread(session, wait.item_id, addresses)) is not None:
        connection_id, thread_id = thread
        return _Asked(connection_id, thread_id, addresses[0] if addresses else None)
    if not addresses or (account := await _account(session, space_id)) is None:
        return None
    return _Asked(account, None, addresses[0])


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
        .where(CaptureThing.item_id == item_id, Connection.mail)
    )
    if addresses:
        query = query.where(func.lower(EmailRow.sender).in_(addresses))
    row = (await session.execute(query.order_by(EmailRow.at.desc()).limit(1))).one_or_none()
    return (row[0], row[1]) if row else None


async def _account(session: AsyncSession, space_id: UUID) -> UUID | None:
    """The one of the task's space, or the only one there is."""
    writes = Connection.mail, Connection.granted.contains([Permission.MAIL_DRAFTS.value])
    rows = (await session.execute(select(Connection.id, Connection.space_id).where(*writes))).all()
    of_space = [each.id for each in rows if each.space_id == space_id]
    found = of_space or [each.id for each in rows]
    return found[0] if len(found) == 1 else None
