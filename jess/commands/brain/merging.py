"""
Two pages that become one (features §16): the text of the one that stays, and the links of every page to the other.

Each fact keeps how Jess knows it, each entry of the history its line, and each link the page it leads to. Whose pages
they are, and who may join them, is for the command that asks (`people.join`, `brain.merge_pages`).
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.conflicts import join_conflicts, reword_facts
from jess.commands.brain.entries import Entry
from jess.commands.brain.page import FACTS, HISTORY, LINKS, Page
from jess.commands.brain.paths import link_to, resolve
from jess.commands.brain.provenance import digest_of, join_sources
from jess.commands.brain.recorded import write_pages
from jess.db.brain_models import BrainPage


@dataclass(frozen=True)
class Merged:
    # Every page that changes, as it is from now on: the one that stays is always one of them
    pages: dict[str, Page]
    # The two as they are with their links alone changed, before they are one
    kept: Page
    gone: Page


def merged(pages: Mapping[str, bytes], gone: str, into: str) -> Merged:
    """Once the page at `gone` is part of the one at `into`."""
    left = [path for path in pages if path != gone]
    after = {path: _following(path, path, pages, gone, into) for path in left}
    changed = {path: page for path, page in after.items() if page is not None}
    kept = changed.get(into) or Page.read(pages[into])
    other = _following(gone, into, pages, gone, into) or Page.read(pages[gone])
    return Merged(changed | {into: _both(kept, other, into, left)}, kept, other)


def _following(source: str, to: str, pages: Mapping[str, bytes], gone: str, into: str) -> Page | None:
    """A page at `source`, soon at `to`, with links that lead where they did, or to `into`. None: none changes."""
    before = page = Page.read(pages[source])
    left = [path for path in pages if path != gone]
    for link in before.links:
        if (leads := resolve(link, source, pages)) is None:
            continue
        target = into if leads == gone else leads
        if resolve(link, to, left) != target:
            page = page.with_links_to(link_to(target, to, left), lambda name, link=link: name == link)
    return page if page != before else None


def _both(page: Page, other: Page, path: str, pages: Collection[str]) -> Page:
    known = [entry for name in (FACTS, LINKS, HISTORY) for entry in other.entries(name)]
    rest = "".join(line for line in other.without(known).lines[other.body :] if not _is_own_heading(line)).strip()
    if rest:
        page = page.adding_text(rest)
    for entry in other.entries(FACTS):
        same = page.with_fact(entry.fact)
        # One that is there says how it is known better, or stays as it is; a new one keeps its very line
        page = same if len(same.facts) == len(page.facts) else _with(page, FACTS, entry)
    for entry in other.entries(LINKS):
        there = {resolve(link, path, pages) or link for link in page.links} | {path}
        leads = {resolve(link, path, pages) or link for link in Page.of(entry.text).links}
        if not leads or not leads <= there:
            page = _with(page, LINKS, entry)
    for entry in other.entries(HISTORY):
        if entry.text not in {each.text for each in page.entries(HISTORY)}:
            page = _with(page, HISTORY, entry)
    return page


def _with(page: Page, section: str, entry: Entry) -> Page:
    return Page.of(page.adding(section, "\n".join(entry.as_written)).text)


def _is_own_heading(line: str) -> bool:
    return line.startswith("#") and line.strip("# \t\r\n").casefold() in {
        name.casefold() for name in (FACTS, LINKS, HISTORY)
    }


async def merge_pages(session: AsyncSession, pages: Mapping[str, bytes], gone: str, into: str, summary: str) -> None:
    """
    Write it: the page that goes, the one that stays and those that link to it, with what is kept of their facts.

    Who the page that goes was about is nobody's page any more: a person's row is moved before.
    """
    one = merged(pages, gone, into)
    before = {path: Page.read(content) for path, content in pages.items() if path in one.pages or path == gone}
    for path, page in (one.pages | {into: one.kept, gone: one.gone}).items():
        await reword_facts(session, path, before[path], page)
    there = {digest_of(fact.text): fact.known.confidence.strength for fact in one.kept.facts}
    theirs = {digest_of(fact.text): fact.known.confidence.strength for fact in one.gone.facts}
    better = {digest for digest, strength in theirs.items() if strength > there.get(digest, -1)}
    await join_sources(session, gone, into, better)
    query = select(BrainPage.path, BrainPage.id).where(BrainPage.path.in_([gone, into]))
    ids = {path: page_id for path, page_id in await session.execute(query)}  # noqa: C416 - typed rows
    await join_conflicts(session, ids[gone], ids[into])
    now = {path: (pages[path], page) for path, page in one.pages.items()}
    await write_pages(session, {gone: (pages[gone], None)} | now, summary)
