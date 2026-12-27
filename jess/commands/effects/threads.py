"""
Whose a thread of emails is (features §18): the people and companies in it, and the projects of the items linked to it.

An item is linked to a thread by what you took from its emails: a task found in one (`jess.commands.mail_sorting`). Code
made the link, and you said yes to the item. A recipient who isn't in the thread, nor of the company of someone who is,
is another matter for it, so a reply that adds them has a warning too.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.effects.actions import Declared
from jess.commands.effects.deciding import Wanted, register_check
from jess.commands.effects.emails import ThreadRef
from jess.commands.effects.saying import bold, listed
from jess.commands.effects.your_words import names, your_words
from jess.commands.items.common import Preset
from jess.commands.people.from_mail import own_addresses
from jess.commands.people.views import Channel
from jess.db.capture_models import CaptureThing
from jess.db.item_models import Item
from jess.db.mail_models import EmailRow
from jess.db.mail_sorting_models import SortedEmail
from jess.db.people_models import ContactAddress, Person
from jess.db.run_models import RunSource

_SUBJECT = 80


@dataclass(frozen=True)
class Linked:
    """The items linked to a thread, and every project they are in, by title."""

    items: frozenset[UUID] = frozenset()
    projects: dict[UUID, str] = field(default_factory=dict)


async def linked_to(session: AsyncSession, thread: ThreadRef | None) -> Linked:
    if thread is None:
        return Linked()
    items = (
        select(CaptureThing.item_id)
        .join(SortedEmail, SortedEmail.capture_id == CaptureThing.capture_id)
        .join(EmailRow, EmailRow.id == SortedEmail.email_id)
        .where(EmailRow.connection_id == thread.connection_id, EmailRow.thread_id == thread.thread_id)
        .where(CaptureThing.item_id.is_not(None))
    )
    found = {each for each in (await session.execute(items)).scalars() if each is not None}
    if not found:
        return Linked()
    up = select(Item.id, Item.title, Item.preset, Item.parent_id).where(Item.id.in_(found)).cte("up", recursive=True)
    up = up.union(select(Item.id, Item.title, Item.preset, Item.parent_id).join(up, Item.id == up.c.parent_id))
    rows = await session.execute(select(up.c.id, up.c.title).where(up.c.preset == Preset.PROJECT))
    return Linked(frozenset(found), {row.id: row.title for row in rows})


async def other_threads(
    session: AsyncSession, sources: Sequence[RunSource], declared: Declared, linked: Linked
) -> list[str]:
    """Those the run read that aren't of everyone it goes to, by their subject."""
    read = [
        ThreadRef(connection_id=each.connection_id, thread_id=each.thread_id)
        for each in sources
        if each.connection_id and each.thread_id
    ]
    if not read:
        return []
    own = await own_addresses(session)
    to = {each.address.lower() for each in declared.recipients} - own
    companies = await _companies_of(session, to)
    found = []
    for thread in dict.fromkeys(read):
        inside, subject = await _in_thread(session, thread)
        theirs = set((await _companies_of(session, inside)).values()) - {None}
        others = {each for each in to if each not in inside and companies.get(each) not in theirs}
        same_project = thread != declared.thread and bool(
            linked.projects.keys() & (await linked_to(session, thread)).projects.keys()
        )
        if (others or not declared.recipients) and not same_project:
            found.append(f"the emails {bold(subject, _SUBJECT)}" if subject else "emails without a subject")
    return found


async def _in_thread(session: AsyncSession, thread: ThreadRef) -> tuple[set[str], str]:
    query = select(EmailRow).where(
        EmailRow.connection_id == thread.connection_id, EmailRow.thread_id == thread.thread_id
    )
    rows = (await session.execute(query.order_by(EmailRow.at))).scalars().all()
    people = {each.lower() for row in rows for each in (row.sender, *row.to_addresses, *row.cc_addresses) if each}
    return people, rows[0].subject if rows else ""


async def _companies_of(session: AsyncSession, addresses: Collection[str]) -> dict[str, UUID | None]:
    company = func.coalesce(ContactAddress.organisation_id, Person.organisation_id)
    query = (
        select(func.lower(ContactAddress.address), company)
        .outerjoin(Person, Person.id == ContactAddress.person_id)
        .where(func.lower(ContactAddress.address).in_(addresses), ContactAddress.claimed_by.is_(None))
        .where(ContactAddress.channel == Channel.EMAIL, company.is_not(None))
    )
    return {address: company_id for address, company_id in await session.execute(query)}


@register_check
async def files(session: AsyncSession, wanted: Wanted) -> str | None:
    """A file goes with a text only as you said, by its name: what is in it is nowhere else on the card."""
    if not wanted.declared.files or not wanted.declared.reaches_others:
        return None
    yours = "\n".join(await your_words(session, wanted.asker.run_id))
    unnamed = [bold(each or "a file without a name") for each in wanted.declared.files if not names(yours, each)]
    return f"You didn't name what goes with it: {listed(unnamed)}." if unnamed else None
