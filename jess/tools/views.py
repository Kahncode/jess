"""
The tool that opens the list or the week on what the user asks to see (features §19b), and keeps it once they say so.

The model gives names, in the user's words: code looks each up among what there is. One that is nobody's, or that two
things share, opens nothing: the model is told, and asks.
"""

from collections.abc import Iterable
from typing import Annotated, Literal
from urllib.parse import urlencode
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import OPEN_STATUSES, ItemRef, Owner, Preset, Status, count
from jess.commands.items.filters import DueWhen, ItemFilter, PlannedWhen, ViewFilter, conditions
from jess.commands.items.labels import LabelState, LabelView
from jess.commands.kept_views import Asked, KeepView, ViewKind, ViewName
from jess.commands.wording import key_of
from jess.db.item_models import Item, Label
from jess.db.models import Space
from jess.db.scheduling_models import Window
from jess.outside.sources import Whose, declare
from jess.tools.registry import CHAT_ONLY, Call, Result, tool

type Kind = Literal["space", "project", "label", "window", "goal"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
_GOALS = (Preset.GOAL, Preset.OBJECTIVE)
_PATHS = {ViewKind.LIST: "/projects", ViewKind.WEEK: "/week"}
# The filters by name, and what the address calls each (`web/src/routes/views/filter.ts`)
_NAMED: tuple[Kind, ...] = ("space", "project", "label", "window", "goal")
_MOST_CLOSE = 10


class ViewWanted(BaseModel):
    """Every filter given narrows the view. A name is the one the user said, never an id."""

    model_config = ConfigDict(extra="forbid")
    # What to call it, in a few words: "Home stuff"
    name: ViewName
    # The user's own words that ask for it
    asked: Asked
    # The list, unless they ask for the week
    kind: ViewKind = ViewKind.LIST
    space: Name | None = None
    project: Name | None = None
    # A life area, such as health
    label: Name | None = None
    # A part of their week, such as evenings: what is planned in it
    window: Name | None = None
    goal: Name | None = None
    owner: Owner | None = None
    # Left out: all that is open. `waiting`: on someone
    status: Status | None = None
    due: DueWhen | None = None
    planned: PlannedWhen | None = None
    # Only once they said to keep the view
    keep: bool = False


class ViewOpened(BaseModel):
    opened: bool = True
    # How many tasks it finds now
    tasks: int
    # It is beside their list from now on
    kept: bool


class NoSuchName(BaseModel):
    """Nothing of that kind has this name, or several have: those it may be."""

    kind: Kind
    name: str
    # What has exactly this name, of another kind
    but_is_a: list[Kind]
    may_be_items: list[ItemRef]
    may_be_labels: list[LabelView]
    # Of spaces and windows, which only the user names
    may_be: list[str]


class NotOpened(BaseModel):
    """Nothing was opened or kept: ask the user what they meant, and never pick one yourself."""

    opened: bool = False
    not_found: list[NoSuchName]


declare(ViewOpened, Whose.YOURS)
declare(NoSuchName, Whose.YOURS)
declare(NotOpened, Whose.YOURS)

type _Named = Space | Item | Label | Window


def _name_of(row: _Named) -> str:
    return row.title if isinstance(row, Item) else row.name


async def _read_named(session: AsyncSession) -> dict[Kind, list[_Named]]:
    """All a filter can name, as the app's own menus offer it."""
    is_open = Item.status.in_(OPEN_STATUSES)
    queries = {
        "space": select(Space).order_by(Space.id),
        "project": select(Item).where(Item.preset == Preset.PROJECT, is_open).order_by(Item.id),
        "label": select(Label).where(Label.state == LabelState.IN_USE).order_by(Label.id),
        "window": select(Window).order_by(Window.id),
        "goal": select(Item).where(Item.preset.in_(_GOALS), is_open).order_by(Item.id),
    }
    return {kind: list((await session.execute(queries[kind])).scalars()) for kind in _NAMED}


def _called(name: str, rows: Iterable[_Named]) -> list[_Named]:
    return [row for row in rows if key_of(_name_of(row)) == key_of(name)]


def _no_such(kind: Kind, name: str, known: dict[Kind, list[_Named]]) -> NoSuchName:
    said = key_of(name)
    close = _called(name, known[kind]) or [row for row in known[kind] if said and said in key_of(_name_of(row))]
    if not close and kind in ("space", "label", "window"):
        # Few enough to say them all
        close = known[kind]
    close = close[:_MOST_CLOSE]
    return NoSuchName(
        kind=kind,
        name=name,
        but_is_a=[other for other in _NAMED if other != kind and _called(name, known[other])],
        may_be_items=[ItemRef(id=row.id, title=row.title) for row in close if isinstance(row, Item)],
        may_be_labels=[LabelView.model_validate(row, from_attributes=True) for row in close if isinstance(row, Label)],
        may_be=[row.name for row in close if isinstance(row, Space | Window)],
    )


async def _look_up(session: AsyncSession, wanted: ViewWanted) -> ViewFilter | NotOpened:
    known, ids, not_found = await _read_named(session), dict[str, UUID](), list[NoSuchName]()
    for kind in _NAMED:
        if (name := getattr(wanted, kind)) is None:
            continue
        found = _called(name, known[kind])
        if len(found) == 1:
            ids[f"{kind}_id"] = found[0].id
        else:
            not_found.append(_no_such(kind, name, known))
    if not_found:
        return NotOpened(not_found=not_found)
    others = wanted.model_dump(include={"owner", "status", "due", "planned"})
    return ViewFilter.model_validate(ids | others)


async def _tasks(session: AsyncSession, where: ViewFilter) -> int:
    """How many the list shows: the open ones, unless a status was asked for."""
    asked = ItemFilter(**dict(where), statuses=None if where.status else OPEN_STATUSES)
    tasks = Item.preset.not_in((Preset.PROJECT, *_GOALS))
    return await count(session, select(Item.id).where(tasks, *await conditions(session, asked)))


def address_of(wanted: ViewWanted, where: ViewFilter) -> str:
    """Where the app shows it: what the address says there is all it goes by."""
    said = {kind: getattr(where, f"{kind}_id") for kind in _NAMED}
    said |= {"who": where.owner, "status": where.status, "due": where.due, "planned": where.planned}
    # Said too when it is every space: the device may have one chosen
    said["space"] = where.space_id or "all"
    said |= {"called": wanted.name, "asked": wanted.asked}
    return f"{_PATHS[wanted.kind]}?{urlencode({name: str(each) for name, each in said.items() if each is not None})}"


@tool(
    "views_show",
    "Open the user's list, or their week, on what they ask to see, such as the tasks of a space that wait for someone."
    " Give the names as they said them: one that isn't there opens nothing, and you ask. Call it again with `keep`"
    " once they say to keep the view.",
    ViewWanted,
    given_to=CHAT_ONLY,
    answers=(ViewOpened, NotOpened),
    commands=(KeepView,),
)
async def show(call: Call, wanted: ViewWanted) -> Result:
    async with call.transaction() as session:
        where = await _look_up(session, wanted)
        tasks = 0 if isinstance(where, NotOpened) else await _tasks(session, where)
    if isinstance(where, NotOpened):
        return Result("Some of these names aren't there", where)
    address = address_of(wanted, where)
    if wanted.keep:
        kept = await call.execute(KeepView(name=wanted.name, kind=wanted.kind, filter=where, asked=wanted.asked))
        address = f"{_PATHS[wanted.kind]}?view={kept.value.id}"
    said = f'{"Kept" if wanted.keep else "Opened"} "{wanted.name}"'
    return Result(said, ViewOpened(tasks=tasks, kept=wanted.keep), opens=address)
