"""`/api/items`: items listed, read, and written through their commands, each with undo (features §3, §4)."""

from datetime import date
from http import HTTPStatus
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from jess.api.dependencies import Session
from jess.api.guard import unlogged
from jess.api.written import Written
from jess.commands import Actor, Command, CommandError, execute
from jess.commands.briefing.asking import SayHowLong
from jess.commands.items.body import SaveBody
from jess.commands.items.change import ChangeItem, ItemChanges
from jess.commands.items.common import Body, ItemView, Owner, Status, Took
from jess.commands.items.create import CreateItem, NewItem
from jess.commands.items.filters import DueWhen, ItemFilter, PlannedWhen
from jess.commands.items.lifecycle import BringBack, Complete, Drop
from jess.commands.items.lists import ItemSummary, Sort, list_items
from jess.commands.items.log import EntryKind, EntryText, EventView, write_to_log
from jess.commands.items.read import ItemDetail, read_item
from jess.commands.items.structure import ChangeParent, MoveToSpace
from jess.commands.items.waiting import SetAside, SetWaiting, What, Who
from jess.commands.learning.split_run import SplitProgress, read_split, start_split
from jess.commands.people.items import ItemPeople, PersonIds, SetItemPeople
from jess.commands.places.commands import Address, NewPlace, PlaceName, SetPlace, SourceRef
from jess.commands.places.lookup import place_now
from jess.commands.places.views import PlaceSource
from jess.commands.series import clock
from jess.commands.settings import read_settings
from jess.commands.sources.views import PassageOf, said_of_item

router = APIRouter(prefix="/items", tags=["items"])
REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such item"},
    HTTPStatus.CONFLICT: {"description": "Refused: `error` says why"},
}
MAX_PAGE = 2000


async def run[T](session: Session, command: Command[T]) -> Written[T]:
    done = await execute(session, command, actor=Actor.YOU)
    return Written.of(done)


class ItemPageOut(BaseModel):
    items: list[ItemSummary]
    # Give it as `offset` for the next page; None on the last
    next_offset: int | None


class BodySave(BaseModel):
    body: Body
    # The revision the edit started from: the item's `body_revision_id` when it was read
    base_revision_id: UUID | None


class Finish(BaseModel):
    # Drop the open items under it too; without it, a finish with open items is refused with their number
    drop_open: bool = False


class Wait(BaseModel):
    who: Who
    what: What
    chase_on: date


class Parent(BaseModel):
    # None: under no parent
    parent_id: UUID | None


class People(BaseModel):
    """Those it is with from now on, by their ids."""

    person_ids: PersonIds
    # Whether it is planned only when all of them can be reached; left out, as it is
    reach_people: bool | None = None


class SpaceMove(BaseModel):
    space_id: UUID


class TypedPlace(BaseModel):
    source: Literal[PlaceSource.TYPED]
    address: Address


class HomePlace(BaseModel):
    """Your home address, from your settings."""

    source: Literal[PlaceSource.HOME]


class ContactPlace(BaseModel):
    """A contact's address, as `GET /api/places/contacts` gave it: only now is it stored."""

    source: Literal[PlaceSource.CONTACT]
    ref: SourceRef
    name: PlaceName
    address: Address


class GooglePlace(BaseModel):
    """A suggestion of `GET /api/places/found`, with the `lookup` it came from, which this ends."""

    source: Literal[PlaceSource.GOOGLE]
    ref: SourceRef
    # What you typed to find it: Google's own name and address are never stored (D103)
    typed: Address
    lookup: UUID


ChosenPlace = Annotated[TypedPlace | HomePlace | ContactPlace | GooglePlace, Field(discriminator="source")]


class NoHomeError(CommandError):
    code = "no_home"

    def __init__(self) -> None:
        super().__init__("Your settings have no home address")


class LogEntry(BaseModel):
    kind: Literal[EntryKind.NOTE, EntryKind.COMMENT]
    text: EntryText


@router.get("")
async def get_items(  # noqa: PLR0913 - the filters
    session: Session,
    *,
    space_id: UUID | None = None,
    project_id: UUID | None = None,
    label_id: UUID | None = None,
    owner: Owner | None = None,
    status: Annotated[list[Status] | None, Query(description="Every status but dropped when not given")] = None,
    due_before: date | None = None,
    due_after: date | None = None,
    goal_id: UUID | None = None,
    window_id: UUID | None = None,
    due: DueWhen | None = None,
    planned: PlannedWhen | None = None,
    sort: Sort = Sort.CREATED,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = 100,
) -> ItemPageOut:
    where = ItemFilter(
        space_id=space_id,
        project_id=project_id,
        label_id=label_id,
        owner=owner,
        statuses=tuple(status) if status else None,
        due_before=due_before,
        due_after=due_after,
        goal_id=goal_id,
        window_id=window_id,
        due=due,
        planned=planned,
    )
    page = await list_items(session, where, sort=sort, offset=offset, limit=limit)
    return ItemPageOut(items=page.items, next_offset=page.next_offset)


@router.post("", responses=REFUSED)
async def create_item(session: Session, body: NewItem) -> Written[ItemView]:
    return await run(session, CreateItem(**body.model_dump(exclude_unset=True)))


@router.get("/{item_id}", responses=REFUSED)
async def get_item(session: Session, item_id: UUID) -> ItemDetail:
    return await read_item(session, item_id)


@router.get("/{item_id}/sources", responses=REFUSED)
@unlogged
async def get_sources(session: Session, item_id: UUID) -> list[PassageOf]:
    """The passages of files and emails it came from, or was changed by, the oldest first: someone else's words."""
    return await said_of_item(session, item_id)


@router.patch("/{item_id}", responses=REFUSED)
async def change_item(session: Session, item_id: UUID, body: ItemChanges) -> Written[ItemView]:
    return await run(session, ChangeItem(item_id=item_id, **body.model_dump(exclude_unset=True)))


@router.put("/{item_id}/body", responses=REFUSED)
async def save_body(session: Session, item_id: UUID, body: BodySave) -> Written[ItemView]:
    """Refused with 409 `body_changed`, with `yours` and `current`, when the body changed since `base_revision_id`."""
    return await run(session, SaveBody(item_id=item_id, body=body.body, base_revision_id=body.base_revision_id))


@router.post("/{item_id}/complete", responses=REFUSED)
async def complete(session: Session, item_id: UUID, body: Finish) -> Written[ItemView]:
    """Refused with 409 `open_items` and their number in `open`, unless `drop_open`."""
    return await run(session, Complete(item_id=item_id, drop_open=body.drop_open))


@router.post("/{item_id}/drop", responses=REFUSED)
async def drop(session: Session, item_id: UUID) -> Written[ItemView]:
    return await run(session, Drop(item_id=item_id))


@router.post("/{item_id}/bring-back", responses=REFUSED)
async def bring_back(session: Session, item_id: UUID) -> Written[ItemView]:
    return await run(session, BringBack(item_id=item_id))


@router.post("/{item_id}/set-aside", responses=REFUSED)
async def set_aside(session: Session, item_id: UUID) -> Written[ItemView]:
    return await run(session, SetAside(item_id=item_id))


@router.post("/{item_id}/wait", responses=REFUSED)
async def wait(session: Session, item_id: UUID, body: Wait) -> Written[ItemView]:
    return await run(session, SetWaiting(item_id=item_id, who=body.who, what=body.what, chase_on=body.chase_on))


class HowLong(BaseModel):
    took: Took


@router.post("/{item_id}/took", responses=REFUSED)
async def say_how_long(session: Session, item_id: UUID, body: HowLong) -> Written[ItemView]:
    """How long a task that is done took, next to its estimate. Refused with 409 `not_done`."""
    return await run(session, SayHowLong(item_id=item_id, took=body.took))


class SplitStarted(BaseModel):
    run_id: UUID


@router.post("/{item_id}/split", responses=REFUSED)
async def split(session: Session, item_id: UUID) -> SplitStarted:
    """Have a model write its steps, which are then added under it. Refused with 409 `not_to_split`."""
    return SplitStarted(run_id=await start_split(session, item_id))


@router.get("/{item_id}/split/{run_id}", responses=REFUSED)
async def get_split(session: Session, item_id: UUID, run_id: UUID) -> SplitProgress:
    """How that split goes: once done, what it added, with its change set, or why it added nothing."""
    return await read_split(session, item_id, run_id)


@router.put("/{item_id}/people", responses=REFUSED)
async def set_people(session: Session, item_id: UUID, body: People) -> Written[ItemPeople]:
    """Who it is with, in place of those it was with, and whether it needs to reach them (D140)."""
    return await run(
        session, SetItemPeople(item_id=item_id, person_ids=body.person_ids, reach_people=body.reach_people)
    )


@router.put("/{item_id}/parent", responses=REFUSED)
async def change_parent(session: Session, item_id: UUID, body: Parent) -> Written[ItemView]:
    """Refused with 409 `parent_loop` when it is the item or under it, or `blocks_loop` or `blocks_what_is_in_it`."""
    return await run(session, ChangeParent(item_id=item_id, parent_id=body.parent_id))


@router.put("/{item_id}/space", responses=REFUSED)
async def move_to_space(session: Session, item_id: UUID, body: SpaceMove) -> Written[ItemView]:
    """Moves it out of its parent too. Refused with 409 `blocks_loop` when something would then wait for itself."""
    return await run(session, MoveToSpace(item_id=item_id, space_id=body.space_id))


@router.put("/{item_id}/place", responses=REFUSED)
async def set_place(request: Request, session: Session, item_id: UUID, body: ChosenPlace) -> Written[ItemView]:
    """Where the item happens. One of your places by its id, or none: change its `place_id`."""
    return await run(session, SetPlace(item_id=item_id, place=await _new_place(request, session, body)))


async def _new_place(request: Request, session: Session, chosen: ChosenPlace) -> NewPlace:
    match chosen:
        case TypedPlace():
            return NewPlace(source=chosen.source, address=chosen.address)
        case ContactPlace():
            return NewPlace(source=chosen.source, address=chosen.address, name=chosen.name, source_ref=chosen.ref)
        case HomePlace():
            address = (await read_settings(session)).home_place
            if address is None:
                raise NoHomeError
            return NewPlace(source=chosen.source, address=address)
        case GooglePlace():
            state = request.app.state
            # Ends the lookup at Google, and has the name and address at hand for the page
            await place_now(session, state.secrets, state.places, chosen.ref, clock.now(), chosen.lookup)
            return NewPlace(source=chosen.source, address=chosen.typed, source_ref=chosen.ref)


@router.post("/{item_id}/log", responses=REFUSED)
async def add_to_log(session: Session, item_id: UUID, body: LogEntry) -> Written[EventView]:
    """A note or a comment, in Activity too, never undone: the update log is append-only."""
    done = await write_to_log(session, item_id, body.kind, body.text, actor=Actor.YOU)
    return Written.of(done)
