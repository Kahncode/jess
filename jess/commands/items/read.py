"""One item with its parts: labels, parent and children, links, waits, update log, progress and how it repeats."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.item_work.views import JessAtWork, JessMade, jess_at_work, jess_made
from jess.commands.items.at_work import AgentAtWork, at_work
from jess.commands.items.common import ItemRef, ItemView, get_item, view
from jess.commands.items.labels import LabelView
from jess.commands.items.links import LinkKind
from jess.commands.items.lists import ItemSummary, Progress, labels_of, listed, progress_of, summaries
from jess.commands.items.log import EventView
from jess.commands.items.next_step import NextStep, next_steps
from jess.commands.pace.reading import planned_length
from jess.commands.people.views import with_people
from jess.commands.places.views import PlaceView, read_place
from jess.commands.scheduling.parts import NamedPerson
from jess.commands.series.views import OccurrenceView, Repeating, current_occurrences, repeating
from jess.db.models import Change, ChangeSet, Item, ItemEvent, ItemLink, WaitingOn
from jess.db.slow_burn_models import SlowBurn


class LinkOut(BaseModel):
    id: UUID
    kind: LinkKind
    # `to`: this item blocks or serves the other; `from`: the other blocks or serves this one
    direction: Literal["to", "from"]
    item: ItemRef


class WaitView(BaseModel):
    id: UUID
    who: str
    what: str
    chase_on: date
    opened_at: datetime
    closed_at: datetime | None


class ItemDetail(ItemView):
    # How long a plan makes it, from `estimate_min`, which stays as it was said, and how long such things take you
    planned_min: int | None
    labels: list[LabelView]
    parent: ItemRef | None
    children: list[ItemSummary]
    links: list[LinkOut]
    # The open wait, while the item waits
    wait: WaitView | None
    # Every wait, newest first, the open one included
    waits: list[WaitView]
    # The update log, oldest first
    log: list[EventView]
    # Where it happens
    place: PlaceView | None
    # Who it is with
    people: list[NamedPerson]
    progress: Progress | None
    next_step: NextStep | None
    # You want it left alone: it isn't brought up as something you never get to
    left_alone: bool
    # A repeating item's oldest open occurrence: the one ticking it finishes
    occurrence: OccurrenceView | None
    # Another agent of yours is on it: leave it to that one until then
    agent_at_work: AgentAtWork | None
    # What Jess is doing on it, in the background
    jess_at_work: JessAtWork | None
    jess_made: JessMade | None
    # Since when Jess does nothing here. None: it isn't paused on the item itself
    jess_paused_since: datetime | None
    # How it repeats, and its past and next occurrences
    repeat: Repeating


async def _links(session: AsyncSession, item_id: UUID) -> list[LinkOut]:
    rows = await session.execute(
        select(ItemLink, Item.id, Item.title)
        .join(Item, or_(Item.id == ItemLink.to_item_id, Item.id == ItemLink.from_item_id) & (Item.id != item_id))
        .where(or_(ItemLink.from_item_id == item_id, ItemLink.to_item_id == item_id))
        .order_by(ItemLink.id)
    )
    return [
        LinkOut(
            id=link.id,
            kind=LinkKind(link.kind),
            direction="to" if link.from_item_id == item_id else "from",
            item=ItemRef(id=other_id, title=title),
        )
        for link, other_id, title in rows
    ]


async def _left_alone(session: AsyncSession, item_id: UUID) -> bool:
    return bool(await session.scalar(select(SlowBurn.left_alone).where(SlowBurn.item_id == item_id)))


async def _paused_since(session: AsyncSession, item: Item) -> datetime:
    paused = select(ChangeSet.created_at).join(Change, Change.change_set_id == ChangeSet.id)
    paused = paused.where(Change.table_name == "items", Change.row_id == item.id)
    paused = paused.where(Change.after["jess_paused"].astext == "true").order_by(Change.id.desc()).limit(1)
    return await session.scalar(paused) or item.created_at


async def read_item(session: AsyncSession, item_id: UUID) -> ItemDetail:
    item = await get_item(session, item_id)
    parent = None if item.parent_id is None else await get_item(session, item.parent_id)
    children = await session.execute(listed().where(Item.parent_id == item.id).order_by(Item.id))
    waits = [
        WaitView.model_validate(wait, from_attributes=True)
        for wait in await session.scalars(
            select(WaitingOn).where(WaitingOn.item_id == item.id).order_by(WaitingOn.id.desc())
        )
    ]
    log = [
        EventView.model_validate(event, from_attributes=True)
        for event in await session.scalars(select(ItemEvent).where(ItemEvent.item_id == item.id).order_by(ItemEvent.id))
    ]
    return ItemDetail(
        **view(item).model_dump(),
        planned_min=await planned_length(session, item),
        labels=(await labels_of(session, [item.id])).get(item.id, []),
        parent=None if parent is None else ItemRef(id=parent.id, title=parent.title),
        children=await summaries(session, list(children)),
        links=await _links(session, item.id),
        wait=next((wait for wait in waits if wait.closed_at is None), None),
        waits=waits,
        log=log,
        place=None if item.place_id is None else await read_place(session, item.place_id),
        people=[
            NamedPerson(id=person_id, name=name) for _, person_id, name in await session.execute(with_people([item.id]))
        ],
        progress=(await progress_of(session, [item.id])).get(item.id),
        next_step=(await next_steps(session, [item.id])).get(item.id),
        left_alone=await _left_alone(session, item.id),
        occurrence=(await current_occurrences(session, [item.id])).get(item.id),
        agent_at_work=(await at_work(session, [item.id])).get(item.id),
        jess_at_work=await jess_at_work(session, item.id),
        jess_made=await jess_made(session, item.id),
        jess_paused_since=await _paused_since(session, item) if item.jess_paused else None,
        repeat=await repeating(session, item.id),
    )
