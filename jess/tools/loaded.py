"""
What a tool's answer holds of yours (tech §1.5): every item, event, page of the brain, file you added, file in Drive and email thread in it, found by its types, whatever the tool.

So a tool can't forget to name a source. `untrusted`: some of its words may be someone else's, as `jess.outside.gate`
finds them: whose words each type holds is declared in `jess.outside.sources`.
"""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.loaded import LoadedPage
from jess.commands.brain.paths import CORE_FACTS
from jess.commands.calendars.views import CalendarEventView
from jess.commands.drive.views import FileRef
from jess.commands.effects.emails import ThreadRef
from jess.commands.injection.origins import event_is_outside, outside_items
from jess.commands.items.common import ItemFields, ItemRef, QuotesItemError
from jess.commands.items.next_step import StepWait
from jess.commands.layer import CommandError
from jess.commands.mcp.using import ServiceAnswer
from jess.commands.sources.views import SourceFile, SourcePassage
from jess.db.calendar_models import CalendarEventRow
from jess.db.connection_models import CalendarRow
from jess.db.run_models import RunSource
from jess.db.time_models import Run
from jess.db.user import require_user

# The fields that name items, in any answer
_ITEM_FIELDS = frozenset({"item_id", "item_ids", "parent_id", "waits_for", "due_at_risk", "titles"})


@dataclass
class Loaded:
    items: set[UUID] = field(default_factory=set)
    # Of these, those it holds more of than the title
    whole: set[UUID] = field(default_factory=set)
    # The ids of their rows in the copy of the calendars
    events: set[UUID] = field(default_factory=set)
    # Of the brain, by their paths
    pages: dict[str, LoadedPage] = field(default_factory=dict)
    # The sources, each with the passages it holds: none for its name alone
    sources: dict[UUID, set[UUID]] = field(default_factory=dict)
    # Of an account's mail
    threads: set[ThreadRef] = field(default_factory=set)
    # Of an account's Drive
    files: set[FileRef] = field(default_factory=set)
    # The servers that answered
    servers: dict[UUID, bool] = field(default_factory=dict)
    untrusted: bool = False


# About you alone, and in every run: no project's or person's, for the check on what goes out (D139)
CORE_LOADED = {CORE_FACTS: LoadedPage(path=CORE_FACTS, untrusted=False)}


def loaded_in(content: BaseModel) -> Loaded:
    found = Loaded()
    for model in _models(content):
        if isinstance(model, ItemFields | ItemRef):
            found.items.add(model.id)
        elif isinstance(model, CalendarEventView):
            found.events.add(model.id)
        elif isinstance(model, LoadedPage):
            found.pages[model.path] = model
        elif isinstance(model, SourceFile):
            found.sources.setdefault(model.source_id, set())
        elif isinstance(model, SourcePassage):
            found.sources.setdefault(model.source_id, set()).add(model.passage_id)
        elif isinstance(model, ThreadRef | FileRef):
            _name_in_account(found, model)
        elif isinstance(model, ServiceAnswer):
            found.servers[model.server_id] = model.untrusted
        for name in _ITEM_FIELDS & type(model).model_fields.keys():
            found.items.update(_ids(getattr(model, name)))
        found.whole.update(_whole(model))
        found.untrusted |= getattr(model, "untrusted", False) is True
    return found


def _name_in_account(found: Loaded, model: ThreadRef | FileRef) -> None:
    if isinstance(model, ThreadRef):
        found.threads.add(model)
    else:
        found.files.add(model)


def _whole(model: BaseModel) -> set[UUID]:
    """The item it holds more of than the title: all of it, or whom it waits on."""
    if isinstance(model, ItemFields):
        return {model.id}
    return {model.item_id} if isinstance(model, StepWait) else set()


def loaded_in_refusal(error: CommandError) -> Loaded | None:
    """A refusal is an answer too: one that quotes items gives the run their words."""
    return Loaded(items=set(error.item_ids), whole=set(error.item_ids)) if isinstance(error, QuotesItemError) else None


def _models(value: object) -> Iterator[BaseModel]:
    if isinstance(value, BaseModel):
        yield value
        for name in type(value).model_fields:
            yield from _models(getattr(value, name))
    elif isinstance(value, dict):
        for each in value.values():
            yield from _models(each)
    elif isinstance(value, list | tuple):
        for each in value:
            yield from _models(each)


def _ids(value: object) -> set[UUID]:
    if isinstance(value, UUID):
        return {value}
    return {each for each in value if isinstance(each, UUID)} if isinstance(value, list | tuple | dict) else set()


async def record_sources(session: AsyncSession, run_id: UUID, loaded: Loaded) -> None:
    """Add them to the run's sources, once each, and taint the run when some words may be someone else's."""
    shared = {"user_id": await require_user(session), "run_id": run_id}
    none = {"item_id": None, "calendar_id": None, "event_id": None, "page": None, "projects": [], "people": []}
    none |= {"connection_id": None, "thread_id": None, "source_id": None, "segment_id": None, "file_id": None}
    tainted = await outside_items(session, loaded.items, loaded.whole)
    rows = [
        {"kind": "item", **none, "item_id": item_id, "untrusted": item_id in tainted}
        for item_id in sorted(loaded.items)
    ]
    event = CalendarEventRow
    ids = CalendarRow.external_id.label("calendar_id"), event.external_id.label("event_id")
    events = (
        select(*ids, event_is_outside().label("untrusted"))
        .join(CalendarRow, CalendarRow.id == event.calendar_id)
        .where(event.id.in_(loaded.events))
    )
    rows += [{"kind": "event", **none, **row} for row in (await session.execute(events)).mappings()]
    rows += [
        {"kind": "page", **none, "page": path, "projects": each.projects, "people": each.people}
        | {"untrusted": each.untrusted}
        for path, each in sorted(loaded.pages.items())
    ]
    rows += [
        {"kind": "source", **none, "source_id": source_id, "segment_id": segment_id, "untrusted": True}
        for source_id, segments in sorted(loaded.sources.items())
        for segment_id in sorted(segments) or [None]
    ]
    # Someone else is in it
    rows += [
        {"kind": "thread", **none, **each.model_dump(), "untrusted": True} for each in sorted(loaded.threads, key=str)
    ]
    rows += [{"kind": "file", **none, **each.model_dump(), "untrusted": True} for each in sorted(loaded.files, key=str)]
    rows += [
        {"kind": "server", **none, "connection_id": server_id, "untrusted": untrusted}
        for server_id, untrusted in sorted(loaded.servers.items())
    ]
    if rows:
        values = [{"id": uuid.uuid7(), **shared, **row} for row in rows]
        await session.execute(insert(RunSource).on_conflict_do_nothing(), values)
    if loaded.untrusted or any(row["untrusted"] for row in rows):
        await session.execute(update(Run).where(Run.id == run_id, ~Run.tainted).values(tainted=True))
