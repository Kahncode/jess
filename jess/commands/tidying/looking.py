"""
What the weekly tidying has to look at, found by code (tech §6.2): no model is called for a page that hasn't changed.

A page is looked at again once its text changes, or a link of it leads nowhere any more. Beside it go the pages that may
be the same person or thing, by an address both have or by names that are nearly the same, and those a link to nothing
may have meant. Those read together are a group, small enough for one call.
"""

import re
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.files import version_of
from jess.commands.brain.page import Page
from jess.commands.brain.paths import CORE_FACTS, kind_of, name_of, resolve
from jess.commands.people.alike import folded
from jess.commands.tidying.written import only_jess_wrote
from jess.db.brain_models import BrainPage, TidiedPage
from jess.db.people_models import ContactAddress, Organisation, Person
from jess.db.user import require_user

# In one group, and so in one call of a model
MOST_PAGES = 5
_WORD = re.compile(r"\w+")
# A shorter name is one sign away from too many
_LONG_ENOUGH = 5


@dataclass(frozen=True)
class Group:
    pages: tuple[str, ...]
    # Those it settles: looked at, until they change again
    settles: tuple[str, ...]


@dataclass(frozen=True)
class DeadLink:
    page: str
    link: str
    # The pages it may mean
    near: tuple[str, ...]


@dataclass(frozen=True)
class Look:
    """The brain as it is now, and what may be out of order in it."""

    pages: Mapping[str, bytes]
    # Those only Jess wrote: the others are never changed
    mine: frozenset[str]
    # By page, those that may be the same person or thing. Of Jess's pages alone
    twins: Mapping[str, frozenset[str]]
    dead: tuple[DeadLink, ...]

    def related(self, path: str) -> list[str]:
        """Its twins, the pages its dead links may mean, and those with a dead link that may mean it, or others."""
        links = [each for each in self.dead if path == each.page or path in each.near]
        beside = {other for each in links for other in (each.page, *each.near)}
        return sorted(self.twins.get(path, frozenset())) + sorted(beside - self.twins.get(path, frozenset()) - {path})

    def needs_reading(self, path: str) -> bool:
        return bool(self.related(path)) or len(Page.read(self.pages[path]).facts) > 1

    def groups(self, changed: Collection[str]) -> list[Group]:
        """The changed pages, each once, with those beside it. Those with nothing to compare are in none."""
        found: list[Group] = []
        done: set[str] = set()
        # The one with most beside it first, so that those are read with it, once
        for path in sorted(filter(self.needs_reading, changed), key=lambda each: (-len(self.related(each)), each)):
            if path in done:
                continue
            pages = [path, *self.related(path)][:MOST_PAGES]
            settles = [
                each
                for each in pages
                if each == path or (each in changed and each not in done and set(self.related(each)) <= set(pages))
            ]
            done.update(settles)
            found.append(Group(tuple(pages), tuple(settles)))
        return found


async def look(session: AsyncSession, pages: Mapping[str, bytes]) -> Look:
    pages = {path: content for path, content in pages.items() if path != CORE_FACTS}
    mine = await only_jess_wrote(session, pages)
    names = _Names(pages)
    twins: dict[str, set[str]] = defaultdict(set)
    for path in mine:
        twins[path] |= {each for each in names.near(name_of(path)) & mine if kind_of(each) is kind_of(path)} - {path}
    for together in await _same_address(session):
        for path in together & mine:
            twins[path] |= {each for each in together & mine if kind_of(each) is kind_of(path)} - {path}
    dead = [
        DeadLink(path, link, tuple(sorted(near)))
        for path in sorted(mine)
        for link in _dead_links(path, pages)
        if (near := names.near(link.rpartition("/")[2]) - {path})
    ]
    return Look(pages, frozenset(mine), {path: frozenset(each) for path, each in twins.items() if each}, tuple(dead))


def _dead_links(path: str, pages: Mapping[str, bytes]) -> list[str]:
    links = Page.read(pages[path]).links
    return [link for link in links if resolve(link, path, [*pages, CORE_FACTS]) is None]


class _Names:
    """The pages by what their names share, so that thousands are compared at once."""

    def __init__(self, paths: Iterable[str]) -> None:
        self._by_key: dict[str, set[str]] = defaultdict(set)
        for path in paths:
            for key in _keys(name_of(path)):
                self._by_key[key].add(path)

    def near(self, name: str) -> set[str]:
        close = {path for key in _keys(name) for path in self._by_key.get(key, ())}
        return {path for path in close if _nearly(name, name_of(path))}


def _words(name: str) -> set[str]:
    return set(_WORD.findall(folded(name)))


def _signs(name: str) -> set[str]:
    """What the name is without one of its signs, and whole."""
    whole = "".join(_WORD.findall(folded(name)))
    return (
        {whole, *(whole[:at] + whole[at + 1 :] for at in range(len(whole)))} if len(whole) >= _LONG_ENOUGH else {whole}
    )


def _keys(name: str) -> set[str]:
    return _words(name) | _signs(name)


def _nearly(one: str, other: str) -> bool:
    """The words of one are all in the other, or they are one sign apart. Never with other numbers: "Week 12", "Week 13"."""
    if re.findall(r"\d+", one) != re.findall(r"\d+", other):
        return False
    words, others = _words(one), _words(other)
    return bool(words and others) and (words <= others or others <= words or not _signs(one).isdisjoint(_signs(other)))


async def _same_address(session: AsyncSession) -> list[set[str]]:
    """The pages of people, or of companies, that have a known address in common."""
    row = ContactAddress
    query = (
        select(row.channel, func.lower(row.address), BrainPage.path)
        .outerjoin(Person, Person.id == row.person_id)
        .outerjoin(Organisation, Organisation.id == row.organisation_id)
        .join(BrainPage, BrainPage.id == func.coalesce(Person.page_id, Organisation.page_id))
        .where(row.claimed_by.is_(None))
    )
    found: dict[tuple[str, str], set[str]] = defaultdict(set)
    for channel, address, path in (await session.execute(query)).all():
        found[channel, address].add(path)
    return [paths for paths in found.values() if len(paths) > 1]


# What was looked at already


def digests(pages: Mapping[str, bytes], paths: Iterable[str] | None = None) -> dict[str, str]:
    """What each says, and where its links lead nowhere. `paths`: of those alone, of the pages there are."""
    there = pages if paths is None else [path for path in paths if path in pages]
    said = {path: "\n".join([version_of(pages[path]) or "", *_dead_links(path, pages)]) for path in there}
    return {path: sha256(each.encode("utf-8", "surrogateescape")).hexdigest() for path, each in said.items()}


async def changed_since(session: AsyncSession, now: Mapping[str, str]) -> set[str]:
    """Those not looked at as they are `now`, by their digests, but the core facts, which nothing here touches."""
    query = select(BrainPage.path, TidiedPage.digest).join(TidiedPage, TidiedPage.page_id == BrainPage.id)
    seen = {path: digest for path, digest in await session.execute(query)}  # noqa: C416 - typed rows
    return {path for path, digest in now.items() if path != CORE_FACTS and seen.get(path) != digest}


async def note_looked_at(session: AsyncSession, looked_at: Mapping[str, str]) -> None:
    """`looked_at`: the digest of each page, as it was read."""
    user_id = await require_user(session)
    rows = select(BrainPage.id, BrainPage.path).where(BrainPage.path.in_(looked_at))
    ids: dict[UUID, str] = {page_id: path for page_id, path in await session.execute(rows)}  # noqa: C416 - typed rows
    if ids:
        values = [{"page_id": each, "user_id": user_id, "digest": looked_at[path]} for each, path in ids.items()]
        new = insert(TidiedPage).values(values)
        await session.execute(
            new.on_conflict_do_update(index_elements=[TidiedPage.page_id], set_={"digest": new.excluded.digest})
        )
