"""
`/api/weeks/{week}`: a week's objectives, what is suggested for it, and choosing (features §7; tech §3.5).

`week` is the week's first day as the app shows it, so a Friday, Saturday, Sunday or Monday.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, StringConstraints

from jess.api.dependencies import Session
from jess.api.guard import unlogged
from jess.api.items import REFUSED, run
from jess.api.written import Written
from jess.commands.items.common import ItemView
from jess.commands.items.create import NewItem
from jess.commands.objectives.commands import (
    AddObjective,
    ChooseForWeek,
    DismissSuggestion,
    ItemIds,
    KeepSuggestions,
    RemoveFromWeek,
    SuggestedIds,
)
from jess.commands.objectives.views import FoundItem, WeekView, find_open_items, read_week
from jess.commands.objectives.weeks import Week

router = APIRouter(prefix="/weeks/{week}", tags=["objectives"])


class Choice(BaseModel):
    item_ids: ItemIds


class Settled(BaseModel):
    kept: SuggestedIds
    left: SuggestedIds


@router.get("/objectives")
async def get_objectives(session: Session, week: Week) -> WeekView:
    """The week's objectives, done ones included, and the suggestions: what was chosen before and isn't done."""
    return await read_week(session, week)


@router.post("/objectives", responses=REFUSED)
async def choose(session: Session, week: Week, body: Choice) -> Written[None]:
    """Items chosen for the week, or suggestions kept. Refused as a whole with 409 `closed` when one isn't open."""
    return await run(session, ChooseForWeek(item_ids=body.item_ids, week=week))


@router.get("/objectives/found")
@unlogged
async def find(
    session: Session, week: Week, typed: Annotated[str, StringConstraints(max_length=200), Query(alias="q")] = ""
) -> list[FoundItem]:
    """The open items that hold what is typed, to choose one instead of writing it again."""
    return await find_open_items(session, typed, week)


@router.post("/objectives/new", responses=REFUSED)
async def add(session: Session, week: Week, body: NewItem) -> Written[ItemView]:
    """A new item, chosen for the week in the same change set."""
    return await run(session, AddObjective(week=week, **body.model_dump(exclude_unset=True)))


@router.delete("/objectives/{item_id}", responses=REFUSED)
async def remove(session: Session, week: Week, item_id: UUID) -> Written[None]:
    return await run(session, RemoveFromWeek(item_id=item_id, week=week))


@router.post("/suggestions", responses=REFUSED)
async def settle(session: Session, week: Week, body: Settled) -> Written[None]:
    """The suggestions kept, chosen for the week, and the others, not suggested any more: one change set."""
    return await run(session, KeepSuggestions(kept=body.kept, left=body.left, week=week))


@router.post("/suggestions/{item_id}/dismiss", responses=REFUSED)
async def dismiss(session: Session, week: Week, item_id: UUID) -> Written[None]:
    """Not suggested any more, until it is chosen again."""
    return await run(session, DismissSuggestion(item_id=item_id, week=week))
