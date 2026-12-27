"""
What a source gone through led to, inside the command that carries it out (features §5b, tech §2.9).

Each thing is linked to the passage it was said in, with the excerpt. A fact goes on the page of who or what it is
about, always as a claim. The words of a source go into nothing that is yours: their link holds them.
"""

from collections.abc import Collection, Iterable
from uuid import UUID, uuid7

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.facts import RememberFact
from jess.commands.brain.keeping import page_named
from jess.commands.brain.known import Confidence
from jess.commands.brain.pages import CreatePage
from jess.commands.brain.paths import PageKind
from jess.commands.brain.recorded import brain_files, in_files, settle
from jess.commands.captures.details import CHASE
from jess.commands.captures.reading import Reading, What
from jess.commands.captures.views import Outcome
from jess.commands.items.common import Preset, Status, get_item
from jess.commands.items.waiting import SetWaiting
from jess.commands.people.persons import StartPage, name_from
from jess.commands.people.views import page_of_person
from jess.commands.series import clock
from jess.db.models import Item, Person, WaitingOn
from jess.db.source_models import SourceLink, SourceSegment
from jess.db.user import require_user

_RELATIONS = {Outcome.ADDED: "created", Outcome.MATCHED: "updated", Outcome.REMEMBERED: "evidence"}
_FACT, _WHO = 1000, 200


async def ready_for_facts(session: AsyncSession, readings: Iterable[Reading]) -> None:
    """In a command's `prepare`: what you changed in the brain by hand is recorded first, as for its own commands."""
    if any(each.is_fact for each in readings):
        await settle(session)


async def link_said(
    session: AsyncSession, reading: Reading, *, item_id: UUID | None, page: str | None, outcome: Outcome
) -> None:
    if reading.source is None or (relation := _RELATIONS.get(outcome)) is None:
        return
    segment_id = reading.source.segment_id
    # Its source may be deleted since
    if (await session.execute(select(SourceSegment.id).where(SourceSegment.id == segment_id))).first() is None:
        return
    said = {"item_id": item_id, "page": page, "relation": relation, "excerpt": reading.said}
    row = insert(SourceLink).values(id=uuid7(), user_id=await require_user(session), segment_id=segment_id, **said)
    await session.execute(row.on_conflict_do_nothing())


async def remember(session: AsyncSession, reading: Reading) -> str:
    """The page it is on: the person's, else the project's, else one named by what it is about."""
    assert reading.source is not None  # noqa: S101 - only a source gone through gives facts
    path = await _page_of(session, reading)
    words = " ".join((reading.notes or reading.title).split())[:_FACT]
    fact = RememberFact(path=path, text=words, confidence=Confidence.CLAIMED, source=reading.source.by)
    await fact.apply(session)
    return path


async def _page_of(session: AsyncSession, reading: Reading) -> str:
    there = select(Person.id).where(Person.id.in_(reading.person_ids)).order_by(Person.id)
    if (person_id := (await session.execute(there.limit(1))).scalar_one_or_none()) is not None:
        path = await page_of_person(session, person_id)
        return path or (await StartPage(person_id=person_id).apply(session)).value.path
    kind, name = PageKind.NOTE, reading.title
    if reading.project_id is not None:
        kind, name = PageKind.PROJECT, (await get_item(session, reading.project_id)).title
    name = name_from(name, "What was said")
    pages: Collection[str] = await in_files(brain_files(session).pages)
    return page_named(kind, name, pages) or (await CreatePage(kind=kind, name=name).apply(session)).value.path


async def chase_promise(session: AsyncSession, item: Item, reading: Reading) -> None:
    """Someone promised what this task is about: it waits on them. Only a day and a name you know come from the source."""
    if reading.what is not What.WAITING or item.preset == Preset.PROJECT:
        return
    chase_on = reading.wait.chase_on if reading.wait else None
    open_wait = select(WaitingOn).where(WaitingOn.item_id == item.id, WaitingOn.closed_at.is_(None))
    wait = (await session.execute(open_wait)).scalar_one_or_none() if item.status == Status.WAITING else None
    if wait is not None:
        who, what = wait.who, wait.what
    else:
        known = select(Person.name).where(Person.id.in_(reading.person_ids), ~Person.name_untrusted)
        who = (await session.execute(known.order_by(Person.id).limit(1))).scalar_one_or_none() or "them"
        what = item.title
    chase_on = chase_on or (clock.now() + CHASE).date()
    await SetWaiting(item_id=item.id, who=who[:_WHO], what=what, chase_on=chase_on).apply(session)
