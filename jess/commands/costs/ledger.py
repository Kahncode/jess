"""
The ledger (tech §2.5, §4.7): each call's worst case is reserved before it is sent, then settled from what it used.

Reservations take turns, so two calls can't both take the last of a limit. At a limit, a call of a background run is
refused; one for a message you typed goes on, and counts all the same (D99). A reservation that was never settled, as
when Jess stopped during the call, keeps counting at its worst: a limit is never passed for want of knowing.
"""

import uuid
from dataclasses import dataclass, replace
from decimal import ROUND_UP, Decimal
from uuid import UUID

from sqlalchemy import func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.costs.limits import Limit, Target, all_limits, month_start, used_since
from jess.commands.costs.warnings import warn
from jess.commands.decisions.views import database_now
from jess.commands.items.common import get_item
from jess.commands.items.projects import projects_above
from jess.commands.models.picks import Pick
from jess.commands.models.roles import Role
from jess.db.model_models import CostEntry
from jess.db.time_models import Run
from jess.db.user import require_user

_SMALLEST = Decimal("0.00000001")


@dataclass(frozen=True)
class Purpose:
    """What a call is for: its role, and what its cost is charged to. An item gives its space and project."""

    role: Role
    space_id: UUID | None = None
    project_id: UUID | None = None
    item_id: UUID | None = None
    routine: str | None = None
    run_id: UUID | None = None
    # The agent of yours that asked for it: its run says so
    agent_key_id: UUID | None = None


@dataclass(frozen=True)
class Used:
    """What a call used. `estimated`: the provider didn't say, so it is worked out from what went and came."""

    cost: Decimal
    read_tokens: int | None = None
    written_tokens: int | None = None
    estimated: bool = False


NOTHING = Used(cost=Decimal(0), read_tokens=0, written_tokens=0)


@dataclass(frozen=True)
class Reserved:
    entry_id: UUID


@dataclass(frozen=True)
class OverLimit:
    """No room in this limit: nothing was reserved, so nothing may be sent."""

    limit: Limit


async def reserve(  # noqa: PLR0913 - what the entry says
    session: AsyncSession,
    purpose: Purpose,
    pick: Pick,
    worst: Decimal | None,
    *,
    typed: bool,
    instead: bool = False,
) -> Reserved | OverLimit:
    """
    Reserve the most the call can cost in every limit it counts against, or say which has no room.

    `worst`: None for a call that costs nothing, which no limit stops. `instead`: it wasn't the first of its list.
    In a transaction of its own, committed before the call is sent: a refusal keeps its card.
    """
    user_id = await require_user(session)
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"costs:{user_id}"})
    # The time once it is its turn: the transaction's own may be of the month before
    now = (await session.execute(select(func.clock_timestamp()))).scalar_one()
    since, amount = await month_start(session, now), (worst or Decimal(0)).quantize(_SMALLEST, ROUND_UP)
    purpose, projects = await _charged_to(session, purpose)
    if not typed and worst is not None:
        for limit in await _limits_on(session, purpose, projects):
            if await used_since(session, limit.target, since) + amount > limit.amount:
                await warn(session, limit, since, stopped=True)
                return OverLimit(limit)
    entry_id = uuid.uuid7()
    tags = {name: getattr(purpose, name) for name in ("space_id", "project_id", "item_id", "routine", "run_id")}
    tags["agent_key_id"] = purpose.agent_key_id
    values = {"id": entry_id, "user_id": user_id, "role": purpose.role.value, "created_at": now}
    values |= {"place": pick.place.value, "model": pick.model, "instead": instead}
    await session.execute(insert(CostEntry).values(**values, **tags, typed=typed, reserved=amount))
    return Reserved(entry_id)


async def settle(session: AsyncSession, entry_id: UUID, used: Used) -> None:
    """Record what the call cost, once: the rest of what was reserved is free again. Then warn, if a limit is near."""
    values = {
        "cost": used.cost.quantize(_SMALLEST, ROUND_UP),
        "read_tokens": used.read_tokens,
        "written_tokens": used.written_tokens,
        "estimated": used.estimated,
        "settled_at": await database_now(session),
    }
    settled = (
        update(CostEntry)
        .where(CostEntry.id == entry_id, CostEntry.settled_at.is_(None))
        .values(**values)
        .returning(CostEntry)
    )
    if (entry := (await session.execute(settled)).scalar_one_or_none()) is None or used.cost == 0:
        return
    if entry.run_id is not None:
        # Also of a run that was stopped meanwhile: it is billed all the same
        added = Run.cost + (entry.cost or NOTHING.cost)
        await session.execute(update(Run).where(Run.id == entry.run_id).values(cost=added))
    charged = Purpose(Role(entry.role), entry.space_id, entry.project_id, entry.item_id, entry.routine)
    charged = replace(charged, agent_key_id=entry.agent_key_id)
    projects = [project_id for project_id, _ in await projects_above(session, entry.project_id)]
    since = await month_start(session)
    for limit in await _limits_on(session, charged, projects):
        await warn(session, limit, since)


async def limit_reached(session: AsyncSession, purpose: Purpose) -> tuple[Limit, Decimal] | None:
    """The first limit the purpose's calls count against that is used up, and what is used of it."""
    purpose, projects = await _charged_to(session, purpose)
    since = await month_start(session)
    for limit in await _limits_on(session, purpose, projects):
        if (used := await used_since(session, limit.target, since, settled=True)) >= limit.amount:
            return limit, used
    return None


async def room_left(session: AsyncSession, purpose: Purpose) -> Decimal:
    """What the purpose's calls may still cost this month: the least of its limits, with what is reserved counted."""
    purpose, projects = await _charged_to(session, purpose)
    since = await month_start(session)
    limits = await _limits_on(session, purpose, projects)
    return min([limit.amount - await used_since(session, limit.target, since) for limit in limits])


async def _charged_to(session: AsyncSession, purpose: Purpose) -> tuple[Purpose, list[UUID]]:
    """The purpose with its item's space and project, and every project above, whose limits hold too. Its run says who asked."""
    if purpose.run_id is not None:
        asked = select(Run.agent_key_id).where(Run.id == purpose.run_id)
        purpose = replace(purpose, agent_key_id=(await session.execute(asked)).scalar_one_or_none())
    if purpose.item_id is not None:
        item = await get_item(session, purpose.item_id)
        purpose = replace(purpose, space_id=item.space_id)
    above = [project_id for project_id, _ in await projects_above(session, purpose.item_id or purpose.project_id)]
    if purpose.item_id is not None:
        purpose = replace(purpose, project_id=above[0] if above else None)
    elif purpose.project_id is not None and purpose.space_id is None:
        purpose = replace(purpose, space_id=(await get_item(session, purpose.project_id)).space_id)
    return purpose, above


async def _limits_on(session: AsyncSession, purpose: Purpose, projects: list[UUID]) -> list[Limit]:
    def applies(target: Target) -> bool:
        return (
            target.everything
            or (target.space_id is not None and target.space_id == purpose.space_id)
            or (target.project_id is not None and target.project_id in projects)
            or (target.routine is not None and target.routine == purpose.routine)
            or (target.agent_key_id is not None and target.agent_key_id == purpose.agent_key_id)
        )

    return [limit for limit in await all_limits(session) if applies(limit.target)]
