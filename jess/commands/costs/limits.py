"""
Your limits a month (features §21): one for everything, $20 until you change it, and optional ones.

A limit on a space, a project, a routine or the key of another agent comes on top: a call needs room in each that applies to it. A project's
covers the projects inside it. What a month is follows your home time zone.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, model_validator
from sqlalchemy import ColumnElement, and_, delete, func, insert, select, true, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import close
from jess.commands.decisions.views import DecisionState, database_now
from jess.commands.items.common import Preset, subtree
from jess.commands.layer import Command, Done, NotFoundError
from jess.commands.runs.cards import home_zone
from jess.commands.runs.registry import RoutineName, label_of, routine_named
from jess.commands.spaces import SpaceNotFoundError
from jess.db.agent_models import AgentKeyRow
from jess.db.model_models import Allowance, CostEntry
from jess.db.models import Decision, Item, Space
from jess.db.time_models import Routine
from jess.db.user import require_user

DEFAULT_LIMIT = Decimal(20)
NEAR = Decimal("0.8")
Amount = Annotated[Decimal, Field(ge=0, le=100_000, decimal_places=2), PlainSerializer(float, return_type=float)]


class Level(StrEnum):
    OK = "ok"
    # From 80%
    NEAR = "near"
    REACHED = "reached"


class NoProjectError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such project")


class NoRoutineError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such routine")


class NoAgentError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such key")


class Target(BaseModel):
    """What a limit is on: a space, a project, a routine or an agent of yours, by its key; none of them: everything."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    space_id: UUID | None = None
    project_id: UUID | None = None
    routine: RoutineName | None = None
    agent_key_id: UUID | None = None

    @model_validator(mode="after")
    def _one(self) -> Self:
        if sum(each is not None for each in (self.space_id, self.project_id, self.routine, self.agent_key_id)) > 1:
            msg = "A limit is on one thing: a space, a project, a routine or an agent"
            raise ValueError(msg)
        return self

    @property
    def everything(self) -> bool:
        return self == EVERYTHING

    @property
    def key(self) -> str:
        """It in a card's matter."""
        named = (("space", self.space_id), ("project", self.project_id), ("routine", self.routine))
        named += (("agent", self.agent_key_id),)
        return next((f"{kind}:{value}" for kind, value in named if value is not None), "everything")

    def row(self) -> ColumnElement[bool]:
        """Its row in `allowances`."""
        return and_(
            *(getattr(Allowance, name).is_not_distinct_from(value) for name, value in self.model_dump().items())
        )

    def entries(self) -> ColumnElement[bool]:
        """The calls that count against it."""
        if self.space_id is not None:
            return CostEntry.space_id == self.space_id
        if self.project_id is not None:
            return CostEntry.project_id.in_(subtree(self.project_id))
        if self.agent_key_id is not None:
            return CostEntry.agent_key_id == self.agent_key_id
        return true() if self.routine is None else CostEntry.routine == self.routine


EVERYTHING = Target()
# The kind of a limit's card (`jess.commands.costs.warnings`)
CARD = "costs.limit"


def matter(target: Target) -> str:
    return f"costs:{target.key}"


@dataclass(frozen=True)
class Limit:
    target: Target
    amount: Decimal


def level_of(used: Decimal, amount: Decimal) -> Level:
    if used >= amount:
        return Level.REACHED
    return Level.NEAR if used >= amount * NEAR else Level.OK


async def month_start(session: AsyncSession, at: datetime | None = None) -> datetime:
    """When the month of that moment, or this one, started at home."""
    local = (at or await database_now(session)).astimezone(await home_zone(session))
    return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0, fold=0)


def next_month(start: datetime) -> datetime:
    """The month after the one that starts then."""
    year, month = divmod(start.year * 12 + start.month, 12)
    return start.replace(year=year, month=month + 1)


async def used_since(session: AsyncSession, target: Target, since: datetime, *, settled: bool = False) -> Decimal:
    """What the target's calls cost since then, those under way counted at their most, or left out with `settled`."""
    cost = CostEntry.cost if settled else func.coalesce(CostEntry.cost, CostEntry.reserved)
    counted = func.coalesce(func.sum(cost), 0)
    query = select(counted).where(CostEntry.created_at >= since, target.entries())
    return Decimal((await session.execute(query)).scalar_one())


async def all_limits(session: AsyncSession) -> list[Limit]:
    """The one for everything first, at its default until you set it."""
    rows = (await session.execute(select(Allowance).order_by(Allowance.id))).scalars()
    limits = [Limit(_target(row), row.amount) for row in rows]
    whole = next((limit for limit in limits if limit.target.everything), Limit(EVERYTHING, DEFAULT_LIMIT))
    return [whole, *(limit for limit in limits if not limit.target.everything)]


def _target(row: Allowance) -> Target:
    return Target(space_id=row.space_id, project_id=row.project_id, routine=row.routine, agent_key_id=row.agent_key_id)


async def limit_names(session: AsyncSession, target: Target) -> str:
    """The target's name in plain words, as you know it."""
    if target.space_id is not None:
        return (await session.execute(select(Space.name).where(Space.id == target.space_id))).scalar_one_or_none() or ""
    if target.project_id is not None:
        return (
            await session.execute(select(Item.title).where(Item.id == target.project_id))
        ).scalar_one_or_none() or ""
    if target.routine is not None:
        return await label_of(session, target.routine)
    if target.agent_key_id is not None:
        name = select(AgentKeyRow.name).where(AgentKeyRow.id == target.agent_key_id)
        return (await session.execute(name)).scalar_one_or_none() or ""
    return "everything"


async def _check(session: AsyncSession, target: Target) -> None:
    if target.space_id is not None and await session.get(Space, target.space_id) is None:
        raise SpaceNotFoundError
    if target.project_id is not None:
        project = select(Item.id).where(Item.id == target.project_id, Item.preset == Preset.PROJECT)
        if (await session.execute(project)).first() is None:
            raise NoProjectError
    if target.routine is not None and await routine_named(session, target.routine) is None:
        known = select(Routine.id).where(Routine.name == target.routine)
        if (await session.execute(known)).first() is None:
            raise NoRoutineError
    if target.agent_key_id is not None:
        key = select(AgentKeyRow.id).where(AgentKeyRow.id == target.agent_key_id, AgentKeyRow.removed_at.is_(None))
        if (await session.execute(key)).first() is None:
            raise NoAgentError


async def _close_card(session: AsyncSession, target: Target) -> None:
    """The limit's card asked about another amount: the next call asks again, if it must."""
    ours = Decision.matter_key.startswith(f"{matter(target)}:", autoescape=True)
    cards = select(Decision).where(Decision.kind == CARD, Decision.state == DecisionState.OPEN, ours).with_for_update()
    for card in (await session.execute(cards)).scalars().all():
        await close(session, card, DecisionState.DISMISSED, None)


class SetLimit(Command[None]):
    """Set the most a month for everything, a space, a project, a routine or an agent; None: no limit of its own, or the default."""

    command = "costs.set_limit"
    target: Target = EVERYTHING
    amount: Amount | None

    async def apply(self, session: AsyncSession) -> Done[None]:
        await _close_card(session, self.target)
        for_what = "" if self.target.everything else f" for {await limit_names(session, self.target)}"
        if self.amount is None:
            removed = delete(Allowance).where(self.target.row()).returning(Allowance.id)
            if (await session.execute(removed)).first() is None:
                # Only then: a limit can go whatever its target has become, a project made a task
                await _check(session, self.target)
            said = f"back to ${DEFAULT_LIMIT} a month" if self.target.everything else "removed"
            return Done(f"Cost limit{for_what} {said}", None, space_id=self.target.space_id)
        await _check(session, self.target)
        changed = update(Allowance).where(self.target.row()).values(amount=self.amount).returning(Allowance.id)
        if (await session.execute(changed)).first() is None:
            values: dict[str, Any] = {"id": uuid.uuid7(), "user_id": await require_user(session)}
            await session.execute(insert(Allowance).values(**values, **self.target.model_dump(), amount=self.amount))
        return Done(f"Cost limit{for_what}: ${dollars(self.amount)} a month", None, space_id=self.target.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls(amount=Decimal(30))


def dollars(amount: Decimal) -> str:
    """20, or 12.50."""
    return f"{amount:.0f}" if amount == amount.to_integral_value() else f"{amount:.2f}"
