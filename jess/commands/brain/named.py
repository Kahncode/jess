"""
The rows of the people and companies in the brain (tech §2.2, features §16c): one for each page of theirs.

A person may be there before their page is (D146): the page then is theirs, when it is made for them or when they are
the only one of that name without one.

`follow` is called with every write of a page's row, by a command, by hand or by Jess, so the two never part. A page
that is renamed is the same person: `moved` finds one renamed by hand, and never on a guess, as a person's hours and
known addresses go with it.
"""

from collections.abc import Callable, Mapping
from difflib import SequenceMatcher
from typing import Any
from uuid import UUID, uuid7

from sqlalchemy import delete, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.identity import id_of
from jess.commands.brain.page import Page
from jess.commands.brain.paths import PageKind, kind_of, name_of, same_name
from jess.db.contact_models import KeepInTouch
from jess.db.people_models import ContactAddress, ItemPerson, Organisation, Person
from jess.db.scheduling_models import OpeningHours, TimeRange
from jess.db.user import require_user

_TABLES: dict[PageKind, type[Person | Organisation]] = {PageKind.PERSON: Person, PageKind.COMPANY: Organisation}
# How much of two pages is the same when one is the other, renamed and edited: as git tells it
_SAME = 0.5


def has_row(path: str) -> bool:
    """Whether the page is a person's or a company's."""
    return kind_of(path) in _TABLES


async def without_page(session: AsyncSession, name: str) -> list[UUID]:
    """The people of this name who have no page yet."""
    rows = await session.execute(select(Person.id, Person.name).where(Person.page_id.is_(None)).order_by(Person.id))
    return [person_id for person_id, each in rows if same_name(each) == same_name(name)]


async def follow(session: AsyncSession, page_id: UUID, path: str | None, person_id: UUID | None = None) -> None:
    """
    The person or company of this page, by the page's name. `path`: None when the page is about to go.

    `person_id`: whose page it is, for a new one made for someone who had none.
    """
    mine = None if path is None else _TABLES.get(kind_of(path))
    if mine is not Person:
        await _forget_person(session, page_id)
    if mine is not Organisation:
        await _forget_company(session, page_id)
    if mine is None or path is None:
        return
    name = name_of(path)
    if mine is Person and await _is_new(session, page_id):
        waiting = [person_id] if person_id is not None else await without_page(session, name)
        if len(waiting) == 1:
            await session.execute(update(Person).where(Person.id == waiting[0]).values(page_id=page_id))
    values: dict[str, Any] = {"name": name}
    if mine is Person:
        # Another name is one somebody gave the page
        values["name_untrusted"] = Person.name_untrusted & (Person.name == name)
    there = await session.execute(update(mine).where(mine.page_id == page_id).values(**values).returning(mine.id))
    if there.first() is None:
        values = {"id": uuid7(), "user_id": await require_user(session), "page_id": page_id, "name": name}
        await session.execute(insert(mine).values(**values))


async def _is_new(session: AsyncSession, page_id: UUID) -> bool:
    return (await session.execute(select(Person.id).where(Person.page_id == page_id))).first() is None


async def _forget_person(session: AsyncSession, page_id: UUID) -> None:
    person_id = (await session.execute(select(Person.id).where(Person.page_id == page_id))).scalar_one_or_none()
    if person_id is not None:
        await forget_person(session, person_id)


async def forget_person(session: AsyncSession, person_id: UUID) -> None:
    """With their addresses, hours and rhythm. Their page isn't touched."""
    hours = select(OpeningHours.id).where(OpeningHours.person_id == person_id)
    await session.execute(delete(TimeRange).where(TimeRange.opening_hours_id.in_(hours)))
    for table in (OpeningHours, ContactAddress, ItemPerson, KeepInTouch):
        await session.execute(delete(table).where(table.person_id == person_id))
    await session.execute(delete(Person).where(Person.id == person_id))


async def _forget_company(session: AsyncSession, page_id: UUID) -> None:
    query = select(Organisation.id).where(Organisation.page_id == page_id)
    if (company_id := (await session.execute(query)).scalar_one_or_none()) is None:
        return
    await session.execute(delete(ContactAddress).where(ContactAddress.organisation_id == company_id))
    await session.execute(update(Person).where(Person.organisation_id == company_id).values(organisation_id=None))
    await session.execute(delete(Organisation).where(Organisation.id == company_id))


def moved(ids: Mapping[str, UUID], gone: Mapping[str, bytes], new: Mapping[str, bytes]) -> dict[str, str]:
    """
    The pages renamed by hand: where each is now, with where it was.

    By the id it holds, that of its row (`ids`), first. Without one, the same words under another name, or most of them;
    each time only when no other page may be the one. A page with nothing written in it could be anyone's, so only its
    name tells. `gone` has what the pages were, for those still known.
    """
    before, after = ({path: _words(content) for path, content in pages.items()} for pages in (gone, new))
    found: dict[str, str] = {}

    def pair(same: Callable[[str, str], bool]) -> None:
        olds = [path for path in ids if path not in found.values()]
        news = [path for path in after if path not in found]
        close = [(old, now) for old in olds for now in news if same(old, now)]
        alone = [each for each in close if not any(set(each) & set(other) for other in close if other != each)]
        found.update({now: old for old, now in alone})

    held = {path: id_of(Page.read(content)) for path, content in new.items()}
    pair(lambda old, now: ids[old] == held[now])
    pair(lambda old, now: before.get(old) == after[now] and same_name(name_of(old)) == same_name(name_of(now)))
    pair(lambda old, now: bool(before.get(old)) and before[old] == after[now])
    pair(lambda old, now: _alike(before.get(old, []), after[now]))
    return found


def _words(content: bytes) -> list[str]:
    """What a page says, without what pages share: the frontmatter, the headings and the blank lines."""
    return Page.read(content).written


def _alike(one: list[str], other: list[str]) -> bool:
    return bool(one and other) and SequenceMatcher(None, one, other, autojunk=False).ratio() >= _SAME
