"""
The facts of a page that contradict each other (features §16, D172), shown at its top until you say which is right.

`jess.commands.brain.choosing` asks and takes your answer. A pair is kept by the hashes of its texts, so it shows only
while the page says both, follows them when a link in them changes, and never asks twice.
"""

from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.page import Page
from jess.commands.brain.provenance import digest_of, reword_sources
from jess.commands.brain.read import ConflictView, PageView
from jess.db.brain_models import BrainPage, FactConflict


async def with_conflicts(session: AsyncSession, page: PageView) -> PageView:
    """The page, with the pairs that wait for your answer, each in the page's order."""
    query = select(FactConflict.id, FactConflict.one, FactConflict.other).join(
        BrainPage, BrainPage.id == FactConflict.page_id
    )
    query = query.where(BrainPage.path == page.path, FactConflict.settled.is_(False)).order_by(FactConflict.id)
    found = []
    for conflict_id, one, other in (await session.execute(query)).all():
        facts = {digest: fact for fact in page.facts if (digest := digest_of(fact.text)) in {one, other}}
        if len(facts) > 1:
            found.append(ConflictView(id=conflict_id, facts=list(facts.values())))
    return page.model_copy(update={"conflicts": found}) if found else page


async def join_conflicts(session: AsyncSession, page_id: UUID, into: UUID) -> None:
    """Those of a page that becomes part of another: what was asked there isn't asked again."""
    row = FactConflict
    there = {frozenset(each) for each in await session.execute(select(row.one, row.other).where(row.page_id == into))}
    for each, one, other in (
        await session.execute(select(row.id, row.one, row.other).where(row.page_id == page_id))
    ).all():
        if frozenset((one, other)) not in there:
            await session.execute(update(row).where(row.id == each).values(page_id=into))


async def reword_facts(session: AsyncSession, path: str, before: Page, after: Page) -> None:
    """After a change of the page's links alone: what is kept of the facts that hold one follows their new words."""
    if not (now := _reworded(before, after)):
        return
    await reword_sources(session, path, now)
    page_id = select(BrainPage.id).where(BrainPage.path == path).scalar_subquery()
    row = FactConflict
    for each, one, other in (
        await session.execute(select(row.id, row.one, row.other).where(row.page_id == page_id))
    ).all():
        if one in now or other in now:
            values = {"one": now.get(one, one), "other": now.get(other, other)}
            await session.execute(update(row).where(row.id == each).values(**values))


def _reworded(before: Page, after: Page) -> dict[str, str]:
    """Each fact's hash and the one it has now, when they differ."""
    pairs = zip(before.facts, after.facts, strict=True)
    found = {digest_of(was.text): digest_of(now.text) for was, now in pairs if was.text != now.text}
    there = {digest_of(fact.text) for fact in before.facts}
    return {was: now for was, now in found.items() if now not in there and list(found.values()).count(now) == 1}
