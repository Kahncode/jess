"""`/api/costs`: what models cost this month, what it went to, and your limits (features §21), in US dollars."""

from datetime import date
from http import HTTPStatus
from typing import Any
from uuid import UUID

from fastapi import APIRouter

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.costs.limits import SetLimit
from jess.commands.costs.views import (
    Breakdown,
    ItemCost,
    LimitView,
    Meter,
    read_breakdown,
    read_item_cost,
    read_limits,
    read_meter,
)

router = APIRouter(prefix="/costs", tags=["costs"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such space, project or routine"},
}


@router.get("")
async def get_costs(session: Session) -> Meter:
    """The meter: what this month used, of the limit for everything."""
    return await read_meter(session)


@router.get("/breakdown")
async def get_breakdown(session: Session, month: date | None = None) -> Breakdown:
    """What a month went to, by use, by space and by model. `month`: any day of it; this one by default."""
    return await read_breakdown(session, month)


@router.get("/items/{item_id}", responses={HTTPStatus.NOT_FOUND: {"description": "No such item"}})
async def get_item_cost(session: Session, item_id: UUID) -> ItemCost:
    """What a task or a project cost, this month and since the start."""
    return await read_item_cost(session, item_id)


@router.get("/limits")
async def get_limits(session: Session) -> list[LimitView]:
    """The limit for everything first, then those of a space, a project or a routine, each with what it used."""
    return await read_limits(session)


@router.put("/limits", responses=_REFUSED)
async def set_limit(session: Session, body: SetLimit) -> Written[list[LimitView]]:
    """Set one limit, or with no `amount`, remove it: the one for everything goes back to its default."""
    done = await execute(session, body, actor=Actor.YOU)
    return Written(change_set_id=done.change_set_id, summary=done.summary, value=await read_limits(session))
