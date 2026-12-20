"""`/api/items`: items listed, read, and written through their commands, each with undo (features §3, §4)."""

from datetime import date
from http import HTTPStatus
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor, Command, execute
from jess.commands.items.body import SaveBody
from jess.commands.items.change import ChangeItem, ItemChanges
from jess.commands.items.common import Body, ItemView, Owner, Status
from jess.commands.items.create import CreateItem, NewItem
from jess.commands.items.lifecycle import BringBack, Complete, Drop
from jess.commands.items.lists import ItemFilter, ItemSummary, Sort, list_items
from jess.commands.items.log import EntryKind, EntryText, EventView, write_to_log
from jess.commands.items.read import ItemDetail, read_item
from jess.commands.items.structure import ChangeParent, MoveToSpace
from jess.commands.items.waiting import SetAside, SetWaiting, What, Who

router = APIRouter(prefix="/items", tags=["items"])
REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such item"},
    HTTPStatus.CONFLICT: {"description": "Refused: `error` says why"},
}
MAX_PAGE = 2000


async def run[T](session: Session, command: Command[T]) -> Written[T]:
    done = await execute(session, command, actor=Actor.YOU)
    return Written(change_set_id=done.change_set_id, value=done.value)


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


class SpaceMove(BaseModel):
    space_id: UUID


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
    )
    page = await list_items(session, where, sort=sort, offset=offset, limit=limit)
    return ItemPageOut(items=page.items, next_offset=page.next_offset)


@router.post("", responses=REFUSED)
async def create_item(session: Session, body: NewItem) -> Written[ItemView]:
    return await run(session, CreateItem(**body.model_dump(exclude_unset=True)))


@router.get("/{item_id}", responses=REFUSED)
async def get_item(session: Session, item_id: UUID) -> ItemDetail:
    return await read_item(session, item_id)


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


@router.put("/{item_id}/parent", responses=REFUSED)
async def change_parent(session: Session, item_id: UUID, body: Parent) -> Written[ItemView]:
    """Refused with 409 `parent_loop` when the parent is the item or under it."""
    return await run(session, ChangeParent(item_id=item_id, parent_id=body.parent_id))


@router.put("/{item_id}/space", responses=REFUSED)
async def move_to_space(session: Session, item_id: UUID, body: SpaceMove) -> Written[ItemView]:
    """Refused with 409 `inside_parent` for an item with a parent: it stays in its parent's space."""
    return await run(session, MoveToSpace(item_id=item_id, space_id=body.space_id))


@router.post("/{item_id}/log", responses=REFUSED)
async def add_to_log(session: Session, item_id: UUID, body: LogEntry) -> Written[EventView]:
    """A note or a comment, in Activity too, never undone: the update log is append-only."""
    done = await write_to_log(session, item_id, body.kind, body.text, actor=Actor.YOU)
    return Written(change_set_id=done.change_set_id, value=done.value)
