"""
Which items, labels, events and pages' names hold words that may be someone else's (tech §1.3).

Those that came from outside (`items.tainted`), and those a tainted run wrote in since: its title, its notes, whom it
waits on, or its log. An agent whose key isn't trusted writes as a tainted run does (`change_sets.outside`). A label is one whose name a tainted run wrote. Taint only spreads, so rewriting them yourself doesn't clear one.
An event is one its calendar says so of, or one of yours whose words a tainted run wrote.
A page's name, so a person's or a company's, is one a tainted run gave; the words in a page say themselves whose they are (`jess.commands.brain.loaded`).
"""

from collections.abc import Collection
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, exists, or_, select, union
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.agent_models import AgentNote
from jess.db.brain_models import BrainPage
from jess.db.calendar_models import CalendarEventRow
from jess.db.calendar_write_models import EventChangeRow
from jess.db.connection_models import CalendarRow
from jess.db.effect_models import EffectRow
from jess.db.item_work_models import ItemWork
from jess.db.models import Change, ChangeSet, Item, ItemEvent, Label, WaitingOn
from jess.db.people_models import Organisation, Person
from jess.db.time_models import Run
from shared.calendar_contract import OwnEventAction

# What writes an event's words, not its time alone
_WRITES_WORDS = (
    OwnEventAction.CREATE,
    OwnEventAction.CREATE_WITH_GUESTS,
    OwnEventAction.CREATE_TIME_OFF,
    OwnEventAction.CHANGE,
    OwnEventAction.CHANGE_WITH_GUESTS,
)


def _changed(table: str, *columns: str) -> Any:  # noqa: ANN401 - a query of ids
    """The rows of a table whose words a tainted run wrote."""
    runs = select(Run.change_set_id).where(Run.tainted, Run.change_set_id.is_not(None))
    tainted = union(runs, select(ChangeSet.id).where(ChangeSet.outside))
    wrote = or_(*(Change.after.has_key(name) for name in columns))
    return select(Change.row_id).where(Change.change_set_id.in_(tainted), Change.table_name == table, wrote)


def title_is_outside() -> ColumnElement[bool]:
    """A condition on `items`."""
    return or_(Item.tainted, Item.id.in_(_changed("items", "title")))


def label_is_outside() -> ColumnElement[bool]:
    """A condition on `labels`."""
    return Label.id.in_(_changed("labels", "name"))


def event_is_outside() -> ColumnElement[bool]:
    """A condition on `calendar_events`, joined with `calendars`. Undoing what the run wrote clears the event."""
    event, change = CalendarEventRow, EventChangeRow
    wrote = (
        exists()
        .where(change.calendar_id == CalendarRow.external_id)
        .where(or_(change.event_id == event.external_id, change.event_id == event.series_id))
        .where(EffectRow.id == change.effect_id, EffectRow.tainted, EffectRow.action.in_(_WRITES_WORDS))
        .correlate(event, CalendarRow)
    )
    return or_(event.untrusted, wrote)


def _whole_is_outside() -> ColumnElement[bool]:
    waits = select(WaitingOn.item_id).where(WaitingOn.id.in_(_changed("waiting_on", "who", "what")))
    noted = select(ItemEvent.item_id).join(Run, Run.id == ItemEvent.run_id).where(Run.tainted, ItemEvent.text != "")
    working = select(AgentNote.item_id).where(AgentNote.id.in_(_changed("agent_notes", "link")))
    at_it = (
        select(ItemWork.item_id).join(Run, Run.id == ItemWork.run_id).where(Run.tainted, ItemWork.doing.is_not(None))
    )
    wrote = _changed("items", "title", "body")
    return or_(
        Item.tainted,
        Item.id.in_(wrote),
        Item.id.in_(waits),
        Item.id.in_(noted),
        Item.id.in_(working),
        Item.id.in_(at_it),
    )


async def outside_items(session: AsyncSession, titles: Collection[UUID], whole: Collection[UUID] = ()) -> set[UUID]:
    """Of these items, those whose title, or for `whole` ones anything in them, may be someone else's words."""
    if not titles and not whole:
        return set()
    query = select(Item.id).where(
        or_(Item.id.in_(titles) & title_is_outside(), Item.id.in_(whole) & _whole_is_outside())
    )
    return set((await session.execute(query)).scalars())


async def outside_labels(session: AsyncSession) -> set[UUID]:
    """Of all your labels: they are few."""
    return set((await session.execute(select(Label.id).where(label_is_outside()))).scalars())


async def outside_people(session: AsyncSession) -> set[UUID]:
    """The people and companies that a tainted run named, as it made their page, and the people an email or a contact did."""
    people = select(Person.id).where(or_(Person.name_untrusted, Person.id.in_(_changed("people", "name"))))
    companies = select(Organisation.id).where(Organisation.id.in_(_changed("organisations", "name")))
    return set((await session.execute(union(people, companies))).scalars())


async def outside_page_names(session: AsyncSession) -> set[str]:
    """The paths of the brain's pages that a tainted run named, as it made them, or that have such a person's name."""
    theirs = select(Person.page_id).where(Person.name_untrusted, Person.page_id.is_not(None))
    named = select(BrainPage.path).where(
        or_(BrainPage.id.in_(_changed("brain_pages", "path")), BrainPage.id.in_(theirs))
    )
    return set((await session.execute(named)).scalars())


async def outside_page_links(session: AsyncSession) -> set[str]:
    """The paths of the pages a tainted run wrote in: someone else's words may have put a link there."""
    written = select(BrainPage.path).where(BrainPage.id.in_(_changed("brain_pages", "version")))
    return set((await session.execute(written)).scalars())
