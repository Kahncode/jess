"""The meter, your limits, what a month went to by use, space and model, and what one thing cost (features §21)."""

from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import ColumnElement, Select, SQLColumnExpression, Text, case, cast, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.costs.limits import (
    Level,
    Target,
    all_limits,
    level_of,
    limit_names,
    month_start,
    next_month,
    used_since,
)
from jess.commands.items.common import Preset, get_item, subtree
from jess.commands.money import Dollars
from jess.commands.runs.registry import label_of
from jess.commands.zones import zone_or_utc
from jess.db.model_models import CostEntry, ModelPrice, SpeechModel
from jess.db.models import Item, Space
from shared.models_contract import Place


class LimitView(BaseModel):
    target: Target
    # The space's or project's name, or what the routine is
    name: str
    amount: Dollars
    # Used this month, calls under way counted at their most
    used: Dollars
    level: Level


class Meter(BaseModel):
    """The month against the limit for everything."""

    # The month's first day, at home
    month: date
    used: Dollars
    # Of it, reserved for calls under way
    under_way: Dollars
    limit: Dollars
    level: Level


class CostLine(BaseModel):
    # What `key` is: a routine's name, a project's, a space's id, a role or a model
    kind: Literal["routine", "project", "role", "space", "model"]
    # None: on its own, for no space
    key: str | None
    # None when it has no name left, or never had one: a role's is the app's to say
    name: str | None
    cost: Dollars
    calls: int


class Breakdown(BaseModel):
    month: date
    total: Dollars
    # Each call once: under its routine, or else its project, or else its role
    by_use: list[CostLine]
    by_space: list[CostLine]
    by_model: list[CostLine]


class ItemCost(BaseModel):
    """What a task or a project cost, calls under way counted at their most."""

    this_month: Dollars
    total: Dollars


async def read_item_cost(session: AsyncSession, item_id: UUID) -> ItemCost:
    """A project's is what counts against its limit; any other item's, its own with what is under it."""
    item = await get_item(session, item_id)
    project = item.preset == Preset.PROJECT
    ours = Target(project_id=item_id).entries() if project else CostEntry.item_id.in_(subtree(item_id))
    cost = func.coalesce(CostEntry.cost, CostEntry.reserved)
    this_month = func.sum(cost).filter(CostEntry.created_at >= await month_start(session))
    row = (await session.execute(select(this_month, func.sum(cost)).where(ours))).one()
    return ItemCost(this_month=row[0] or Decimal(0), total=row[1] or Decimal(0))


async def routine_costs(session: AsyncSession) -> dict[str, Decimal]:
    """What each routine cost this month, by its name; one that cost nothing is left out."""
    cost = func.sum(func.coalesce(CostEntry.cost, CostEntry.reserved))
    ours = CostEntry.routine.is_not(None) & (CostEntry.created_at >= await month_start(session))
    rows = (await session.execute(select(CostEntry.routine, cost).where(ours).group_by(CostEntry.routine))).all()
    return {name: spent for name, spent in rows if name is not None}


async def read_meter(session: AsyncSession) -> Meter:
    since = await month_start(session)
    whole = (await all_limits(session))[0]
    used = await used_since(session, whole.target, since)
    waiting = select(func.coalesce(func.sum(CostEntry.reserved), 0)).where(
        CostEntry.created_at >= since, CostEntry.cost.is_(None)
    )
    return Meter(
        month=since.date(),
        used=used,
        under_way=(await session.execute(waiting)).scalar_one(),
        limit=whole.amount,
        level=level_of(used, whole.amount),
    )


async def read_limits(session: AsyncSession) -> list[LimitView]:
    """The one for everything first, then yours."""
    since, views = await month_start(session), []
    for limit in await all_limits(session):
        used = await used_since(session, limit.target, since)
        name, level = await limit_names(session, limit.target), level_of(used, limit.amount)
        views.append(LimitView(target=limit.target, name=name, amount=limit.amount, used=used, level=level))
    return views


async def read_breakdown(session: AsyncSession, month: date | None = None) -> Breakdown:
    """What the month that holds this day went to, this one by default; the dearest first."""
    since, until = await _bounds(session, month)
    within = (CostEntry.created_at >= since) & (CostEntry.created_at < until)
    kind = case(
        (CostEntry.routine.is_not(None), "routine"), (CostEntry.project_id.is_not(None), "project"), else_="role"
    )
    use = func.coalesce(CostEntry.routine, cast(CostEntry.project_id, Text), CostEntry.role)
    uses = await _lines(session, within, kind, use)
    spaces = await _lines(session, within, literal("space"), cast(CostEntry.space_id, Text))
    models = await _lines(session, within, literal("model"), _of_place(CostEntry.place, CostEntry.model))
    projects = await _named(session, select(Item.id, Item.title).where(Item.id.in_(_ids(uses, "project"))))
    names = await _named(session, select(Space.id, Space.name).where(Space.id.in_(_ids(spaces, "space"))))
    listed = await _named(session, select(_of_place(ModelPrice.place, ModelPrice.model), ModelPrice.name))
    listed |= await _named(session, select(SpeechModel.model, SpeechModel.name))
    routines = {line.key: await label_of(session, line.key) for line in uses if line.kind == "routine" and line.key}
    return Breakdown(
        month=since.date(),
        total=sum((line.cost for line in models), Decimal(0)),
        by_use=[_with_name(line, {"routine": routines, "project": projects}.get(line.kind, {})) for line in uses],
        by_space=[_with_name(line, names) for line in spaces],
        by_model=[_with_name(line, listed) for line in models],
    )


def _of_place(place: SQLColumnExpression[str], model: SQLColumnExpression[str]) -> SQLColumnExpression[str]:
    """A model's line: its name there alone for OpenRouter's, which has its maker in it already."""
    return case((place == Place.OPENROUTER.value, model), else_=func.concat(place, "/", model))


def _with_name(line: CostLine, names: Mapping[Any, str]) -> CostLine:
    return line.model_copy(update={"name": names.get(line.key)})


async def _bounds(session: AsyncSession, month: date | None) -> tuple[datetime, datetime]:
    zone = await zone_or_utc(session)
    since = await month_start(session) if month is None else datetime(month.year, month.month, 1, tzinfo=zone)
    return since, next_month(since)


async def _lines(
    session: AsyncSession, within: ColumnElement[bool], kind: SQLColumnExpression[Any], key: SQLColumnExpression[Any]
) -> list[CostLine]:
    counted = select(
        kind.label("kind"), key.label("key"), func.coalesce(CostEntry.cost, CostEntry.reserved).label("cost")
    ).where(within)
    each = counted.subquery()
    cost = func.sum(each.c.cost)
    query = (
        select(each.c.kind, each.c.key, cost, func.count())
        .group_by(each.c.kind, each.c.key)
        .order_by(cost.desc(), each.c.key)
    )
    rows = (await session.execute(query)).all()
    return [CostLine(kind=what, key=key, name=None, cost=cost, calls=calls) for what, key, cost, calls in rows]


def _ids(lines: list[CostLine], kind: str) -> list[UUID]:
    return [UUID(line.key) for line in lines if line.kind == kind and line.key]


async def _named(session: AsyncSession, query: Select[Any, str]) -> dict[str, str]:
    return {str(key): name for key, name in (await session.execute(query)).all()}
