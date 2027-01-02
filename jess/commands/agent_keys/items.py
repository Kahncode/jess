"""
What a key opens (tech §1.20): tasks, projects and goals of its spaces, with their notes and what depends on what.

Narrower than what you see: nobody's names, no places, no wait. The API and the MCP server both answer from here.
"""

from collections.abc import Sequence
from datetime import date, datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.at_work import at_work
from jess.commands.items.common import Body, Estimate, Owner, Preset, Priority, Status, Title, get_item
from jess.commands.items.filters import ItemFilter
from jess.commands.items.links import LinkKind
from jess.commands.items.lists import ItemSummary, list_items, listed, summaries
from jess.commands.layer import NotFoundError
from jess.db.agent import Agent
from jess.db.models import Item, ItemLink, Space

Kind = Literal[Preset.TASK, Preset.PROJECT, Preset.GOAL]
After = Annotated[tuple[UUID, ...], Field(max_length=50)]


class NoSuchSpaceError(NotFoundError):
    def __init__(self, names: Sequence[str]) -> None:
        super().__init__(f"Name one of the spaces this key opens: {', '.join(names) or 'none'}")


class ThingRef(BaseModel):
    id: UUID
    title: str
    status: Status


class Working(BaseModel):
    """An agent at work on it: its key's name, where its work is and when that lapses."""

    by: str
    link: str | None
    until: datetime


class Thing(BaseModel):
    """A task, a project or a goal, as lists show it."""

    id: UUID
    title: str
    kind: Preset
    space: str
    status: Status
    priority: Priority | None
    owner: Owner
    due: date | None
    estimate_min: int | None
    # What it is part of
    parent_id: UUID | None
    # What is done and still open under it; null: nothing is under it
    done: int | None
    open: int | None
    # An agent added it, and the user hasn't kept it yet
    waiting_for_yes: bool
    working: Working | None


class WholeThing(Thing):
    notes: str
    # Give it back to change the notes
    notes_version: UUID | None
    parent: ThingRef | None
    # What is directly under it
    under: list[Thing]
    # What must be done before it, and what waits for it
    after: list[ThingRef]
    before: list[ThingRef]


class ThingsFound(BaseModel):
    items: list[Thing]
    # Where the next ones start; null on the last page
    next_offset: int | None


class ThingsWanted(BaseModel):
    """Each filter given narrows the search. Dropped ones are left out, unless their status is asked for."""

    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = Field(
        default=None, description="Words in the title or the notes"
    )
    space: str | None = Field(default=None, description="The name of one of this key's spaces")
    project_id: UUID | None = Field(default=None, description="Everything under this project or goal, at any depth")
    status: Annotated[tuple[Status, ...], Field(min_length=1)] | None = None
    due_before: date | None = None
    offset: Annotated[int, Field(ge=0)] = 0
    limit: Annotated[int, Field(ge=1, le=100)] = 25


class NewThing(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Title
    kind: Kind = Preset.TASK
    space: str | None = Field(
        default=None,
        description="The name of one of this key's spaces. Leave it out under a parent, or when the key has one space",
    )
    parent_id: UUID | None = Field(default=None, description="The project, goal or task it is part of")
    notes: Body = ""
    priority: Priority | None = None
    due: date | None = None
    estimate_min: Estimate | None = Field(default=None, description="How long it takes, in minutes")
    after: After = Field(default=(), description="The ids of what must be done before it")


class ThingChanges(BaseModel):
    """What to change; the rest stays. A priority, a due date or an estimate given as null is cleared."""

    model_config = ConfigDict(extra="forbid")
    title: Title | None = None
    status: Literal[Status.NOT_STARTED, Status.IN_PROGRESS] | None = None
    priority: Priority | None = None
    due: date | None = None
    estimate_min: Estimate | None = Field(default=None, description="How long it takes, in minutes")
    notes: Body | None = Field(
        default=None, description="The whole new text of its notes. Read them first, and give their notes_version"
    )
    notes_version: UUID | None = Field(default=None, description="The notes_version the new notes started from")
    after: After | None = Field(default=None, description="The ids of all that must be done before it, from now on")

    @model_validator(mode="after")
    def _not_emptied(self) -> Self:
        if any(getattr(self, name) is None for name in self.model_fields_set & {"title", "status", "notes", "after"}):
            msg = "A title, a status, notes and `after` can't be null"
            raise ValueError(msg)
        return self


async def spaces_of(session: AsyncSession, agent: Agent) -> dict[UUID, str]:
    query = select(Space.id, Space.name).where(Space.id.in_(agent.space_ids)).order_by(Space.id)
    return dict((await session.execute(query)).all())


async def space_named(session: AsyncSession, agent: Agent, name: str | None) -> UUID:
    """The key's space of that name; without one, its only space."""
    spaces = await spaces_of(session, agent)
    if name is None and len(spaces) == 1:
        return next(iter(spaces))
    for space_id, each in spaces.items():
        if name is not None and each.casefold() == name.strip().casefold():
            return space_id
    raise NoSuchSpaceError(list(spaces.values()))


async def _things(session: AsyncSession, agent: Agent, items: Sequence[ItemSummary]) -> list[Thing]:
    spaces, working = await spaces_of(session, agent), await at_work(session, [each.id for each in items])
    shared = Thing.model_fields.keys() & ItemSummary.model_fields.keys()
    found: list[Thing] = []
    for each in items:
        noted, progress = working.get(each.id), each.progress
        found.append(
            Thing(
                **each.model_dump(include=shared),
                kind=each.preset,
                space=spaces[each.space_id],
                done=None if progress is None else progress.done,
                open=None if progress is None else progress.open,
                waiting_for_yes=each.state == "candidate",
                working=None if noted is None else Working(by=noted.name, link=noted.link, until=noted.until),
            )
        )
    return found


async def find_things(session: AsyncSession, agent: Agent, wanted: ThingsWanted) -> ThingsFound:
    where = ItemFilter(
        space_id=None if wanted.space is None else await space_named(session, agent, wanted.space),
        project_id=wanted.project_id,
        statuses=wanted.status,
        due_before=wanted.due_before,
        text=wanted.text,
    )
    page = await list_items(session, where, offset=wanted.offset, limit=wanted.limit)
    return ThingsFound(items=await _things(session, agent, page.items), next_offset=page.next_offset)


async def what_blocks(session: AsyncSession, item_id: UUID) -> list[ThingRef]:
    """What must be done before it: of the key's spaces alone, as the database shows it no other."""
    return await _linked(session, ItemLink.from_item_id == Item.id, ItemLink.to_item_id == item_id)


async def _linked(session: AsyncSession, *on: object) -> list[ThingRef]:
    query = select(Item.id, Item.title, Item.status, ItemLink.id.label("link_id"))
    query = query.join(ItemLink, on[0]).where(on[1], ItemLink.kind == LinkKind.BLOCKS)  # pyright: ignore[reportArgumentType]
    rows = await session.execute(query.order_by(Item.id))
    return [ThingRef(id=row.id, title=row.title, status=Status(row.status)) for row in rows]


async def read_thing(session: AsyncSession, agent: Agent, item_id: UUID) -> WholeThing:
    item = await get_item(session, item_id)
    query = listed().where((Item.parent_id == item_id) | (Item.id == item_id)).order_by(Item.id)
    rows = [(row[0], row[1]) for row in await session.execute(query)]
    things = {each.id: each for each in await _things(session, agent, await summaries(session, rows))}
    itself = things.pop(item_id)
    parent = None if item.parent_id is None else await get_item(session, item.parent_id)
    return WholeThing(
        **itself.model_dump(),
        notes=item.body,
        notes_version=item.body_revision_id,
        parent=None if parent is None else ThingRef.model_validate(parent, from_attributes=True),
        under=list(things.values()),
        after=await what_blocks(session, item_id),
        before=await _linked(session, ItemLink.to_item_id == Item.id, ItemLink.from_item_id == item_id),
    )
