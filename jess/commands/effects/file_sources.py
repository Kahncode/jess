"""
Confidentiality of the sources you added (features §18, tech §1.5): what a run had read of them, beside whom its text goes to.

It goes by topic: a passage that is about one project or person may go to that project's people or that person. A
passage of no topic, or of two, and a file read as a whole go to nobody else without a warning, unless your own message
names the file. A thread's may always go to those who are in it.
"""

from pathlib import PurePath
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.effects.actions import Declared
from jess.commands.effects.confidentiality import meant_for
from jess.commands.effects.deciding import Wanted, register_check
from jess.commands.effects.emails import ThreadRef
from jess.commands.effects.saying import bold, listed
from jess.commands.effects.threads import companies_of, linked_to, other_threads
from jess.commands.effects.your_words import names, your_words
from jess.commands.people.from_mail import own_addresses
from jess.commands.people.views import Channel
from jess.db.people_models import ContactAddress, Person
from jess.db.run_models import RunSource
from jess.db.source_models import SourceRow, SourceSegment


@register_check
async def files(session: AsyncSession, wanted: Wanted) -> str | None:
    declared, run_id = wanted.declared, wanted.asker.run_id
    if declared.text is None or not declared.reaches_others or run_id is None:
        return None
    read = (
        select(SourceRow, SourceSegment.project_id, SourceSegment.person_id)
        .select_from(RunSource)
        .outerjoin(SourceRow, SourceRow.id == RunSource.source_id)
        .outerjoin(SourceSegment, SourceSegment.id == RunSource.segment_id)
        .where(RunSource.run_id == run_id, RunSource.source_id.is_not(None))
        .order_by(RunSource.id)
    )
    rows = (await session.execute(read)).all()
    if not rows:
        return None
    linked = await linked_to(session, declared.thread)
    projects, people = await meant_for(session, declared, linked), await _recipients(session, declared)
    yours = "\n".join(await your_words(session, run_id))
    found: list[str] = []
    for source, project_id, person_id in rows:
        if source is None:
            found.append("a file you deleted since")
        elif project_id in projects or person_id in people or _named(yours, source.name):
            continue
        elif source.kind == "thread" and source.connection_id is not None and source.external_id is not None:
            thread = ThreadRef(connection_id=source.connection_id, thread_id=source.external_id)
            found += await other_threads(session, [thread], declared, linked)
        else:
            what = "the notes of" if source.kind == "meeting" else "the file"
            found.append(f"{what} {bold(source.name)}")
    if not found:
        return None
    whom = [bold(each.address) for each in declared.recipients]
    return f"The text uses {listed(dict.fromkeys(found))}, and this goes to {listed(whom) if whom else "people I can't name"}."


def _named(yours: str, name: str) -> bool:
    return names(yours, name) or names(yours, PurePath(name).stem)


async def _recipients(session: AsyncSession, declared: Declared) -> set[UUID]:
    """The people whose matters it may tell: every recipient is them, or of their company, as you confirmed."""
    to = {each.address.lower() for each in declared.recipients} - await own_addresses(session)
    if not to:
        return set()
    address = ContactAddress
    query = select(func.lower(address.address), address.person_id).where(
        func.lower(address.address).in_(to), address.channel == Channel.EMAIL, address.claimed_by.is_(None)
    )
    them = {row[0]: row[1] for row in await session.execute(query)}
    companies = await companies_of(session, to)
    colleagues = select(Person.id, Person.organisation_id).where(Person.organisation_id.in_(set(companies.values())))
    company = {row[0]: row[1] for row in await session.execute(colleagues)}
    return {
        each
        for each in {*company, *them.values()} - {None}
        if all(them.get(one) == each or (one in companies and companies[one] == company.get(each)) for one in to)
    }
