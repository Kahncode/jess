"""
Confidentiality (features §18, tech §1.5): a text a run wrote for someone else, beside all that run had read.

What may go to them: the thing being changed, and what is in the same project, or in one inside it. A project is the
same when the event's title names it: nothing else ties an event to one yet. A thing in no project may go too when your
message names it. Anything else is another matter, and its warning says which, and who would get it.

An email belongs to the people and companies in its thread, and to the projects of the items linked to it (`threads`).

The pages of the brain it had read are `page_sources`'s, and the core facts `core_sharing`'s.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.effects.actions import Declared
from jess.commands.effects.deciding import Wanted, register_check
from jess.commands.effects.emails import ThreadRef
from jess.commands.effects.saying import bold, listed
from jess.commands.effects.threads import Linked, linked_to, other_threads
from jess.commands.effects.your_words import names, titled_by_you, your_words
from jess.commands.items.common import Preset, Status
from jess.db.calendar_models import CalendarEventRow
from jess.db.connection_models import CalendarRow
from jess.db.item_models import Item
from jess.db.mcp_models import McpServerRow
from jess.db.models import Space
from jess.db.run_models import RunSource
from shared.mcp_contract import mcp_connection

_GONE = "something that isn't there any more"


@dataclass
class _Known:
    """An item a run read: where it is, and the projects it is in, the nearest first."""

    title: str
    space_id: UUID
    space: str
    projects: list[tuple[UUID, str]] = field(default_factory=list)


@dataclass(frozen=True)
class _Meant:
    """What may go to the recipients: the thing it changes, these projects of all yours, and what you named."""

    declared: Declared
    projects: dict[UUID, str]
    same: dict[UUID, str]
    yours: str


@register_check
async def confidentiality(session: AsyncSession, wanted: Wanted) -> str | None:
    declared, run_id = wanted.declared, wanted.asker.run_id
    if declared.text is None or not declared.reaches_others or run_id is None:
        return None
    # Those of its chat's earlier turns are among them (`carry_sources`)
    linked = await linked_to(session, declared.thread)
    query = select(RunSource).where(RunSource.run_id == run_id).order_by(RunSource.id)
    sources = (await session.execute(query)).scalars().all()
    of_yours = select(Item.id, Item.title).where(Item.preset == Preset.PROJECT, Item.status != Status.DROPPED)
    projects = {each.id: each.title for each in await session.execute(of_yours.order_by(Item.id))}
    same = _same(declared, projects, linked)
    meant = _Meant(declared, projects, same, "\n".join(await your_words(session, run_id)))
    items = [each.item_id for each in sources if each.item_id and each.item_id not in linked.items]
    found = await _other_items(session, items, meant)
    threads = [
        ThreadRef(connection_id=each.connection_id, thread_id=each.thread_id)
        for each in sources
        if each.connection_id and each.thread_id
    ]
    found += await other_threads(session, threads, declared, linked)
    events = [(each.calendar_id, each.event_id) for each in sources if each.calendar_id and each.event_id]
    found += await _other_events(session, events, meant)
    servers = [each.connection_id for each in sources if each.kind == "server"]
    found += await _other_servers(session, servers, meant)
    if not found:
        return None
    return f"The text uses {listed(dict.fromkeys(found))}, and this goes to {_whom(declared, same)}."


def _same(declared: Declared, projects: dict[UUID, str], linked: Linked) -> dict[UUID, str]:
    return _named_in(declared.changes.title if declared.changes else None, projects) | linked.projects


async def meant_for(session: AsyncSession, declared: Declared, linked: Linked) -> frozenset[UUID]:
    """The projects a text is for, and each one inside them."""
    of_yours = select(Item.id, Item.title).where(Item.preset == Preset.PROJECT, Item.status != Status.DROPPED)
    projects = {each.id: each.title for each in await session.execute(of_yours)}
    same, known = _same(declared, projects, linked).keys(), await _known(session, list(projects))
    return frozenset(each for each, item in known.items() if any(project in same for project, _ in item.projects))


def _named_in(title: str | None, projects: dict[UUID, str]) -> dict[UUID, str]:
    return {each: name for each, name in projects.items() if title and names(title, name)}


async def _other_items(session: AsyncSession, item_ids: Sequence[UUID], meant: _Meant) -> list[str]:
    known, found = await _known(session, item_ids), []
    for item_id in item_ids:
        if (item := known.get(item_id)) is None:
            found.append(_GONE)
        elif item.projects:
            if not any(project_id in meant.same for project_id, _ in item.projects):
                found.append(f"notes from {bold(item.projects[0][1])}")
        elif not names(meant.yours, item.title):
            elsewhere = item.space_id != meant.declared.space_id
            found.append(f"a note from {bold(item.space)}" if elsewhere else f"the note {bold(item.title)}")
    return found


async def _known(session: AsyncSession, item_ids: Sequence[UUID]) -> dict[UUID, _Known]:
    """Each item with every project up its parents, itself included."""
    columns = Item.id, Item.title, Item.preset, Item.parent_id, Item.space_id
    up = select(Item.id.label("source"), *columns).where(Item.id.in_(item_ids)).cte("up", recursive=True)
    up = up.union_all(select(up.c.source, *columns).join(up, Item.id == up.c.parent_id))
    rows = (await session.execute(select(up, Space.name).join(Space, Space.id == up.c.space_id))).all()
    above = {(row.source, row.id): row for row in rows}
    known: dict[UUID, _Known] = {}
    for item_id in {row.source for row in rows}:
        row = above[item_id, item_id]
        item = known[item_id] = _Known(row.title, row.space_id, row.name)
        while row is not None:
            if row.preset == Preset.PROJECT:
                item.projects.append((row.id, row.title))
            row = above.get((item_id, row.parent_id))
    return known


async def _other_events(session: AsyncSession, events: Sequence[tuple[str, str]], meant: _Meant) -> list[str]:
    changes = meant.declared.changes
    changed = (changes.calendar_id, changes.event_id) if changes else None
    known = await _known_events(session, [*events, changed] if changed else events)
    yours, series = await titled_by_you(session, known.values()), {changed}
    if changed in known:
        series.add((changed[0], known[changed].series_id or changed[1]))
    found = []
    for event in events:
        if event == changed:
            continue
        if (row := known.get(event)) is None:
            found.append(_GONE)
            continue
        # The dates of a repeating event are one thing
        if row.series_id is not None and (event[0], row.series_id) in series:
            continue
        # A title someone else or a run wrote doesn't say what it is part of
        projects = _named_in(row.title, meant.projects) if row.id in yours else {}
        if projects.keys() & meant.same.keys() or (not projects and names(meant.yours, row.title)):
            continue
        found.append(f"the event {bold(row.title)}")
    return found


async def _known_events(
    session: AsyncSession, events: Sequence[tuple[str, str]]
) -> dict[tuple[str, str], CalendarEventRow]:
    query = (
        select(CalendarRow.external_id, CalendarEventRow)
        .join(CalendarRow, CalendarRow.id == CalendarEventRow.calendar_id)
        .where(CalendarEventRow.external_id.in_([event_id for _, event_id in events]))
        .execution_options(populate_existing=True)
    )
    return {(calendar_id, row.external_id): row for calendar_id, row in (await session.execute(query)).all()}


async def _other_servers(session: AsyncSession, server_ids: Sequence[UUID | None], meant: _Meant) -> list[str]:
    """What another service you connected answered, unless you named it."""
    query = select(McpServerRow.id, McpServerRow.name).where(McpServerRow.id.in_(server_ids))
    known = {mcp_connection(each.id): each.name for each in await session.execute(query)}
    found = [_GONE for each in server_ids if each and mcp_connection(each) not in known]
    others = [name for each, name in known.items() if each != meant.declared.connection]
    return found + [f"what {bold(name)} answered" for name in others if not names(meant.yours, name)]


def _whom(declared: Declared, same: dict[UUID, str]) -> str:
    """The project they are met for, else each by address: a name may be anyone's."""
    whom = same.values() or [each.address for each in declared.recipients]
    return listed([bold(each) for each in whom]) if whom else "people I can't name"
