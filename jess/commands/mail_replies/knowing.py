"""
What the writer is told beside the emails (features §14): what Jess knows of the people it goes to, and of its project.

The pages of the recipients and their companies, by the addresses you confirmed, then the items linked to the thread and
the pages of their projects. Each is noted as the run's source, so the checks on what goes out know of it.
"""

import json
from collections.abc import Collection
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.brain.files import BrainUnavailableError
from jess.commands.brain.loaded import PageRead, pages_now
from jess.commands.brain.paths import PageKind, kind_of, name_of, same_name
from jess.commands.effects.emails import ThreadRef
from jess.commands.effects.threads import linked_to
from jess.commands.items.read import ItemDetail, read_item
from jess.commands.people.views import Channel
from jess.commands.runs.leases import HeldRun
from jess.db.brain_models import BrainPage
from jess.db.people_models import ContactAddress, Organisation, Person

_MOST_PAGES, _MOST_ITEMS, _LENGTH = 6, 5, 12_000


class Known(BaseModel):
    pages: list[PageRead]
    items: list[ItemDetail]


async def what_jess_knows(
    held: HeldRun, addresses: Collection[str], thread: ThreadRef | None, person_id: UUID | None = None
) -> str:
    """For the prompt, with someone else's words marked. Empty: nothing."""
    from jess.outside.gate import Gate  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.tools.loaded import loaded_in, record_sources  # noqa: PLC0415 - tools use the commands

    async with held.record.transaction() as session:
        linked = await linked_to(session, thread)
        items = [await read_item(session, each) for each in sorted(linked.items)[:_MOST_ITEMS]]
        paths = await _pages_of(session, addresses, person_id)
        # A page belongs to no space, so nothing says that the agent whose chat it is may know it
        try:
            pages = await pages_now(session)
        except BrainUnavailableError:
            found = []
        else:
            titles = {same_name(each) for each in linked.projects.values()}
            paths += [
                path
                for path in pages.content
                if kind_of(path) is PageKind.PROJECT and same_name(name_of(path)) in titles
            ]
            found = [pages.read(each) for each in dict.fromkeys(paths) if each in pages.content][:_MOST_PAGES]
            found = found if held.of_agent is None else []
    if not items and not found:
        return ""
    known = Known(pages=found, items=items)
    loaded = loaded_in(known)
    shown = await Gate(held).answer(known, loaded.items, loaded.whole)
    loaded.untrusted |= shown.untrusted
    async with held.record.transaction() as session:
        await record_sources(session, held.id, loaded)
    return json.dumps(shown.content, ensure_ascii=False)[:_LENGTH]


async def _pages_of(session: AsyncSession, addresses: Collection[str], person_id: UUID | None) -> list[str]:
    company_page, address = aliased(BrainPage), ContactAddress
    query = (
        select(BrainPage.path, company_page.path)
        .select_from(address)
        .outerjoin(Person, Person.id == address.person_id)
        .outerjoin(BrainPage, BrainPage.id == Person.page_id)
        .outerjoin(Organisation, Organisation.id == func.coalesce(address.organisation_id, Person.organisation_id))
        .outerjoin(company_page, company_page.id == Organisation.page_id)
        .where(address.claimed_by.is_(None))
    )
    theirs = (address.channel == Channel.EMAIL) & func.lower(address.address).in_([each.lower() for each in addresses])
    if person_id is not None:
        theirs = theirs | (address.person_id == person_id)
    rows = (await session.execute(query.where(theirs).order_by(address.id))).all()
    return list(dict.fromkeys(each for row in rows for each in row if each))
