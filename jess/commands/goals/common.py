"""What the commands on a goal's number share: how it is known, its values, and its rows."""

import hashlib
import json
from decimal import Decimal
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import close
from jess.commands.decisions.views import DecisionState
from jess.commands.layer import CommandError, NotFoundError
from jess.db.decision_models import Decision
from jess.db.goal_models import Measure

# The card that proposes how to measure a goal
PROPOSES = "goals.measure"


class Method(StrEnum):
    # You say it when asked
    ASKED = "asked"
    # Counted from finished tasks
    DERIVED = "derived"
    # Read by a script of the library, from a page or a service you connected
    SCRIPT = "script"


class Source(StrEnum):
    YOU = "you"
    SCRIPT = "script"


Number = Annotated[Decimal, Field(ge=-(10**12), le=10**12, allow_inf_nan=False, decimal_places=6)]
MeasureName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Unit = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class GoalNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such goal")


class NoMeasureError(CommandError):
    code = "no_measure"

    def __init__(self) -> None:
        super().__init__("It has no measure of its own")


class CountedByItselfError(CommandError):
    code = "counted_by_itself"

    def __init__(self) -> None:
        super().__init__("This number is counted from the tasks done, so it takes no other")


async def find_measure(session: AsyncSession, item_id: UUID, *, lock: bool = False) -> Measure | None:
    query = select(Measure).where(Measure.item_id == item_id).execution_options(populate_existing=True)
    return (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()


def made_for(measure: Measure) -> str:
    """A digest of what its script reads and how the number is called. A look made for another says nothing of it."""
    what = [measure.name, measure.unit, measure.page, str(measure.tool_id), measure.arguments]
    return hashlib.sha256(json.dumps(what, sort_keys=True).encode()).hexdigest()


def plain_number(value: Decimal) -> str:
    """12.50 as "12.5", 10 as "10"."""
    said = f"{value:f}"
    return said.rstrip("0").rstrip(".") if "." in said else said


def proposal_matter(item_id: UUID) -> str:
    return f"{PROPOSES}:{item_id}"


async def close_proposal(session: AsyncSession, item_id: UUID) -> None:
    """You said how it is measured, whatever its card asks."""
    query = select(Decision).where(
        Decision.matter_key == proposal_matter(item_id), Decision.state == DecisionState.OPEN
    )
    for card in (await session.scalars(query.with_for_update())).all():
        await close(session, card, DecisionState.DISMISSED, None)
