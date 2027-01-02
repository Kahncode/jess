"""`/api/goals`: each goal with its number, how it goes, and how it is measured (features §3, D204)."""

from uuid import UUID

from fastapi import APIRouter
from pydantic import AwareDatetime, BaseModel, ConfigDict

from jess.api.dependencies import Session
from jess.api.items import REFUSED, run
from jess.api.written import Written
from jess.commands.goals.common import Number
from jess.commands.goals.measuring import NewMeasure, RemoveMeasure, SetMeasure
from jess.commands.goals.readings import AddReading
from jess.commands.goals.views import GoalDetail, GoalNumber, list_numbers, read_goal

router = APIRouter(prefix="/goals", tags=["goals"])


class NewReading(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: Number
    # When it was so. Null: now
    at: AwareDatetime | None = None


@router.get("")
async def get_goals(session: Session) -> list[GoalNumber]:
    """Every open goal, those in another one too, the oldest first."""
    return await list_numbers(session)


@router.get("/{item_id}", responses=REFUSED)
async def get_goal(session: Session, item_id: UUID) -> GoalDetail:
    """One, whatever its state, with its readings."""
    return await read_goal(session, item_id)


@router.put("/{item_id}/measure", responses=REFUSED)
async def set_measure(session: Session, item_id: UUID, body: NewMeasure) -> Written[None]:
    """How it is measured from now on. One read by a script is read at once, in the background, then at its rhythm."""
    return await run(session, SetMeasure(item_id=item_id, **body.model_dump()))


@router.delete("/{item_id}/measure", responses=REFUSED)
async def remove_measure(session: Session, item_id: UUID) -> Written[None]:
    """Back to the work done on it. 409 `no_measure` when it has none."""
    return await run(session, RemoveMeasure(item_id=item_id))


@router.post("/{item_id}/readings", responses=REFUSED)
async def add_reading(session: Session, item_id: UUID, body: NewReading) -> Written[None]:
    """Where it is, as you say. 409 `counted_by_itself` for a number counted from tasks."""
    return await run(session, AddReading(item_id=item_id, value=body.value, at=body.at))
