"""
Windows, opening hours, scheduling rules, and when an item can happen (features §7, tech §3.6), each write with undo.

Hours and parameters that make no sense answer 422 with the type of what is wrong, such as `ranges_overlap`.
"""

from datetime import timedelta
from http import HTTPStatus
from typing import Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import AwareDatetime, BaseModel, ConfigDict

from jess.api.dependencies import Session
from jess.api.items import REFUSED, run
from jess.api.written import Written
from jess.commands import CommandError
from jess.commands.items.common import Mode
from jess.commands.scheduling.can_happen import if_it_said, when_it_can_happen
from jess.commands.scheduling.item_hours import ItemHours, SetItemHours
from jess.commands.scheduling.kinds import Parameters, Strength
from jess.commands.scheduling.opening import (
    NewOpening,
    OpeningView,
    RemoveOpeningHours,
    SetOpeningHours,
    list_opening_hours,
)
from jess.commands.scheduling.parts import CanHappen
from jess.commands.scheduling.rules import AddRule, ChangeRule, NewRule, RemoveRule, RuleView, list_rules
from jess.commands.scheduling.windows import (
    AddWindow,
    ChangeWindow,
    NewWindow,
    RemoveWindow,
    WindowView,
    list_windows,
)
from jess.providers.events import Period

router = APIRouter(tags=["scheduling"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such window, rule, place, space or item"},
    HTTPStatus.CONFLICT: {"description": "Refused: `error` says why"},
}
LONGEST_PERIOD = timedelta(days=366)
_YEARS = range(2000, 2200)


class BadPeriodError(CommandError):
    status = HTTPStatus.UNPROCESSABLE_ENTITY
    code = "bad_period"

    def __init__(self) -> None:
        super().__init__(f"A period ends after it starts, {LONGEST_PERIOD.days} days later at most")


class RuleChanges(BaseModel):
    """The parameters, all of them and of the same kind, how strict it is, and whether one in your own words is on."""

    model_config = ConfigDict(extra="forbid")
    parameters: Parameters | None = None
    strength: Strength | None = None
    is_on: bool | None = None


class IfItSaid(BaseModel):
    """What the item would say, and the period to look at."""

    model_config = ConfigDict(extra="forbid")
    hours: ItemHours
    starts_at: AwareDatetime
    ends_at: AwareDatetime


def _period(starts_at: AwareDatetime, ends_at: AwareDatetime) -> Period:
    in_years = starts_at.year in _YEARS and ends_at.year in _YEARS
    if not in_years or not timedelta() < ends_at - starts_at <= LONGEST_PERIOD:
        raise BadPeriodError
    return Period(starts_at=starts_at, ends_at=ends_at)


@router.get("/windows")
async def get_windows(session: Session) -> list[WindowView]:
    return await list_windows(session)


@router.post("/windows", responses=_REFUSED)
async def add_window(session: Session, body: NewWindow) -> Written[WindowView]:
    """Refused with 409 `window_name_taken`."""
    return await run(session, AddWindow(**dict(body)))


@router.put("/windows/{window_id}", responses=_REFUSED)
async def change_window(session: Session, window_id: UUID, body: NewWindow) -> Written[WindowView]:
    """Replace its name, time zone and hours, exceptions included."""
    return await run(session, ChangeWindow(window_id=window_id, window=body))


@router.delete("/windows/{window_id}", responses=_REFUSED)
async def remove_window(session: Session, window_id: UUID) -> Written[None]:
    """Refused with 409 `window_in_use` while a rule uses it."""
    return await run(session, RemoveWindow(window_id=window_id))


@router.get("/opening-hours")
async def get_opening_hours(session: Session) -> list[OpeningView]:
    """The opening hours of every place, item and mode that has some. A person's are with the person."""
    return [each for each in await list_opening_hours(session) if each.person_id is None]


@router.put("/places/{place_id}/opening-hours", responses=_REFUSED)
async def set_place_hours(session: Session, place_id: UUID, body: NewOpening) -> Written[OpeningView]:
    """For every item at this place."""
    return await run(session, SetOpeningHours(place_id=place_id, opening=body))


@router.delete("/places/{place_id}/opening-hours", responses=_REFUSED)
async def remove_place_hours(session: Session, place_id: UUID) -> Written[None]:
    return await run(session, RemoveOpeningHours(place_id=place_id))


@router.put("/modes/{mode}/opening-hours", responses=_REFUSED)
async def set_mode_hours(session: Session, mode: Mode, body: NewOpening) -> Written[OpeningView]:
    """For every item of this mode, such as calls."""
    return await run(session, SetOpeningHours(mode=mode, opening=body))


@router.delete("/modes/{mode}/opening-hours", responses=_REFUSED)
async def remove_mode_hours(session: Session, mode: Mode) -> Written[None]:
    return await run(session, RemoveOpeningHours(mode=mode))


@router.get("/rules")
async def get_rules(session: Session) -> list[RuleView]:
    """Every rule, whichever page it was set on, the oldest first."""
    return await list_rules(session)


@router.post("/rules", responses=_REFUSED)
async def add_rule(session: Session, body: NewRule) -> Written[RuleView]:
    """Refused with 409 `rule_exists` when what it applies to has a rule of this kind, of those it has one of."""
    return await run(session, AddRule(**dict(body)))


@router.patch("/rules/{rule_id}", responses=_REFUSED)
async def change_rule(session: Session, rule_id: UUID, body: RuleChanges) -> Written[RuleView]:
    """
    Refused with 409 `other_kind` for the parameters of another kind.

    And `always_on` for one of a known kind turned off. One in your own words changes only by the yes to its card.
    """
    return await run(session, ChangeRule(rule_id=rule_id, **dict(body)))


@router.delete("/rules/{rule_id}", responses=_REFUSED)
async def remove_rule(session: Session, rule_id: UUID) -> Written[None]:
    return await run(session, RemoveRule(rule_id=rule_id))


@router.put("/items/{item_id}/hours", responses=REFUSED)
async def set_item_hours(session: Session, item_id: UUID, body: ItemHours) -> Written[list[RuleView]]:
    """
    The item's own windows, days and weekly maximum, in place of what it said: they are rules, in the list too.

    With `theirs`, the opening hours too, all in one change: those of its place, so of every item there, or its own.
    """
    return await run(session, SetItemHours(item_id=item_id, hours=body))


@router.get("/items/{item_id}/can-happen", responses=REFUSED)
async def get_can_happen(
    session: Session, item_id: UUID, starts_at: AwareDatetime, ends_at: AwareDatetime
) -> CanHappen:
    """
    When it can happen in the period, and its line in parts.

    Refused with 409 `no_time_zone` while no time zone is known, and 422 `bad_period`.
    """
    period = _period(starts_at, ends_at)
    return (await when_it_can_happen(session, [item_id], period))[item_id]


@router.post("/items/{item_id}/can-happen", responses=REFUSED)
async def try_can_happen(session: Session, item_id: UUID, body: IfItSaid) -> CanHappen:
    """The same, if the item said this: what the form shows before it is saved. It changes nothing."""
    return await if_it_said(session, item_id, body.hours, _period(body.starts_at, body.ends_at))
