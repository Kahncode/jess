"""The tools on your items (features §3): find, read, add and change them, on the commands the app itself uses."""

from datetime import date, timedelta
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.in_runs import run_at_work
from jess.commands.captures.matching import maybe_same, open_items
from jess.commands.items.at_work import leave_to_agents
from jess.commands.items.body import SaveBody
from jess.commands.items.change import ChangeItem
from jess.commands.items.common import ItemRef, ItemView, Owner, Preset, Status, get_item
from jess.commands.items.create import CreateItem, NewItem
from jess.commands.items.filters import ItemFilter
from jess.commands.items.labels import LabelName
from jess.commands.items.lifecycle import BringBack, Complete, Drop
from jess.commands.items.lists import ItemSummary, Sort, list_items
from jess.commands.items.projects import nearest_project
from jess.commands.items.read import ItemDetail, read_item
from jess.commands.items.waiting import SetAside, SetWaiting
from jess.commands.layer import CommandError
from jess.commands.learning.areas import NoteArea
from jess.commands.learning.lengths import usual_lengths
from jess.commands.learning.splitting import SplitItem, SplitView, SplitWanted
from jess.commands.objectives.commands import AddObjective
from jess.commands.objectives.weeks import in_formats
from jess.commands.people.items import SetItemPeople
from jess.commands.people.naming import everyone, linked
from jess.commands.zones import zone_or_utc
from jess.db.time_models import Run
from jess.tools.people import AddedThing, PersonName
from jess.tools.registry import Call, Result, command_tool, tool

_MOST_CLOSE = 10


class NotGivenError(CommandError):
    status = 403
    code = "not_given"

    def __init__(self) -> None:
        super().__init__("A task is yours to do only when the user says so in a chat")


class ItemsWanted(BaseModel):
    """Every filter given narrows the search. Dropped items are left out unless their status is asked for."""

    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None
    space_id: UUID | None = None
    # Everything under this item, at any depth
    project_id: UUID | None = None
    label_id: UUID | None = None
    owner: Owner | None = None
    statuses: Annotated[tuple[Status, ...], Field(min_length=1)] | None = None
    due_before: date | None = None
    due_after: date | None = None
    sort: Sort = Sort.CREATED
    offset: Annotated[int, Field(ge=0)] = 0
    limit: Annotated[int, Field(ge=1, le=50)] = 20


class ItemsFound(BaseModel):
    items: list[ItemSummary]
    # Where the next ones start, null on the last page
    next_offset: int | None


class ItemWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: UUID


@tool(
    "items_search",
    "Find tasks, projects and other items, by words in them or by what they are.",
    ItemsWanted,
    answers=ItemsFound,
)
async def search(call: Call, wanted: ItemsWanted) -> Result:
    where = ItemFilter(**wanted.model_dump(exclude={"sort", "offset", "limit"}))
    async with call.transaction() as session:
        page = await list_items(session, where, sort=wanted.sort, offset=wanted.offset, limit=wanted.limit)
    return Result(f"Found {len(page.items)}", ItemsFound(items=page.items, next_offset=page.next_offset))


@tool(
    "items_read",
    "Read one item whole: its notes, labels, links, what is under it and its log.",
    ItemWanted,
    answers=ItemDetail,
)
async def read(call: Call, wanted: ItemWanted) -> Result:
    async with call.transaction() as session:
        item = await read_item(session, wanted.item_id)
    return Result(f'Read "{item.title}"', item)


class NewThing(NewItem):
    """A new item, once it is sure that it isn't one there already."""

    model_config = ConfigDict(extra="forbid")
    # The open items close to it that you were shown, and that are other things
    not_same_as: Annotated[tuple[UUID, ...], Field(max_length=50)] = ()
    # The user said it is for this week: it may take free time of the week by itself
    for_this_week: bool = False
    # The area of life it is in, in one or two words, only when none of the labels fits
    area: LabelName | None = None
    # Who it is with or for, by their names as the user said them. One that several people have is linked to nobody
    people: Annotated[tuple[PersonName, ...], Field(max_length=20)] = ()


class MaybeThere(BaseModel):
    """Nothing was added: one of these may be the same thing."""

    added: bool = False
    maybe_the_same: list[ItemRef]


@tool(
    "items_create",
    "Add an item: a task, a project, a goal… in a space, or under a parent. When open items may be the same thing,"
    " nothing is added and you get them: change the one it is, or call again with the others in not_same_as."
    " Without estimate_min, it takes the usual length of its mode and project, once there is one.",
    NewThing,
    answers=(AddedThing, MaybeThere),
    commands=(CreateItem, AddObjective, NoteArea, SetItemPeople),
)
async def create(call: Call, new: NewThing) -> Result:
    async with call.transaction() as session:
        if new.owner is Owner.JESS:
            await _refuse_unless_in_a_chat(session)
        tainted = await _is_tainted(session, call)
        close = maybe_same(new.title, await open_items(session, without=new.not_same_as))
        now = call.clock().astimezone(await zone_or_utc(session)).date()
        week = await in_formats(session, now - timedelta(days=3))
        people, not_linked = linked(new.people, await everyone(session))
        usual = (await usual_lengths(session)).of(new.mode, await nearest_project(session, new.parent_id))
    if close:
        found = [ItemRef(id=each.id, title=each.title) for each in close[:_MOST_CLOSE]]
        return Result("It may be there already", MaybeThere(maybe_the_same=found))
    given = new.model_dump(include=new.model_fields_set - {"not_same_as", "for_this_week", "area", "people"})
    given |= {"tainted": tainted}
    if usual is not None and new.preset is Preset.TASK and "estimate_min" not in new.model_fields_set:
        given["estimate_min"] = usual
    command = (
        AddObjective.model_validate(given | {"week": week}) if new.for_this_week else CreateItem.model_validate(given)
    )
    done = await call.execute(command)
    if new.area is not None and not tainted:
        await call.execute(NoteArea(item_id=done.value.id, name=new.area))
    added = AddedThing(**dict(done.value), people=[], not_linked=not_linked)
    if people:
        named = await call.execute(SetItemPeople(item_id=done.value.id, person_ids=tuple(people)))
        added = added.model_copy(update={"people": named.value.people})
    return Result(done.summary or "", added)


async def _refuse_unless_in_a_chat(session: AsyncSession) -> None:
    """A task of Jess's starts a run: only you give it one, never a run by itself."""
    run = await run_at_work(session)
    if run is None or run.chat_id is None:
        raise NotGivenError


async def _is_tainted(session: AsyncSession, call: Call) -> bool:
    return (await session.execute(select(Run.tainted).where(Run.id == call.held.id))).scalar_one()


@tool(
    "items_split",
    "Split a big task or project: add its steps under it, at once. Each is one sitting of two hours at most, with its"
    " length. Read it first, and leave out what is under it already.",
    SplitWanted,
    answers=SplitView,
    commands=(SplitItem,),
)
async def split(call: Call, wanted: SplitWanted) -> Result:
    async with call.transaction() as session:
        if (await get_item(session, wanted.item_id)).owner == Owner.JESS:
            # Its steps would be Jess's too
            await _refuse_unless_in_a_chat(session)
        tainted = await _is_tainted(session, call)
        await leave_to_agents(session, [wanted.item_id])
    done = await call.execute(SplitItem(item_id=wanted.item_id, steps=wanted.steps, tainted=tainted))
    return Result(done.summary or "", done.value)


@tool(
    "items_change",
    "Change an item's title, kind, open status or facets, those given alone. A facet given as null is cleared."
    " With `owner` jess, you do the task yourself, in the background, from then on.",
    ChangeItem,
    answers=ItemView,
    commands=(ChangeItem,),
)
async def change(call: Call, wanted: ChangeItem) -> Result:
    async with call.transaction() as session:
        if wanted.owner is Owner.JESS and (await get_item(session, wanted.item_id)).owner != Owner.JESS:
            await _refuse_unless_in_a_chat(session)
    done = await call.execute(wanted)
    return Result(done.summary or "Nothing to change", done.value)


command_tool(
    SaveBody,
    "items_write_notes",
    "Rewrite an item's notes. Read the item first, and give its body_revision_id as base_revision_id.",
    answers=ItemView,
)
command_tool(Complete, "items_complete", "Finish an item, or a repeating one's current occurrence.", answers=ItemView)
command_tool(Drop, "items_drop", "Drop an item, and all that is under it: it won't be done.", answers=ItemView)
command_tool(BringBack, "items_bring_back", "Bring a dropped item back.", answers=ItemView)
command_tool(SetAside, "items_set_aside", "Set an open item aside, until its status changes again.", answers=ItemView)
command_tool(
    SetWaiting, "items_wait", "Mark an item as waiting on someone, for what, and when to chase them.", answers=ItemView
)
