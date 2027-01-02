"""
The run that reads your tasks before a trip (tech §1.3, §3.10): which can only be done at home. One typed call, no tools.

A title may be someone else's words. Whatever it says, all it can do is have a task wait, which the card then says.
"""

from collections.abc import Sequence
from typing import TYPE_CHECKING, Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from jess.assistant import assistant_name
from jess.commands.costs.ledger import Purpose
from jess.commands.layer import CommandError
from jess.commands.models.roles import Role
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.trips.placing import HOLDS, hold, to_read
from jess.commands.trips.waiting import Judged
from jess.db.item_models import Item
from jess.db.trip_models import Trip
from jess.db.user import require_user
from jess.settings import get_settings

if TYPE_CHECKING:
    from pydantic_ai.models import Model

# What one call reads: of more, those due first
_MOST = 200


class WaitsForHome(BaseModel):
    """The numbers of the tasks that can only be done at home."""

    model_config = ConfigDict(extra="forbid")
    waits: Annotated[list[int], Field(max_length=_MOST)]


@agent_job(name="trips.wait_run")
async def read_waiting(held: HeldRun) -> Outcome:
    trip_id = UUID((held.state or {})["trip"])
    async with held.record.transaction() as session:
        trip = await session.scalar(select(Trip).where(Trip.id == trip_id))
        items = await to_read(session, trip, _MOST) if trip else []
    if trip is None or not items:
        return Outcome(result=RunResult.SILENT, output="There is nothing to read for this trip any more")
    try:
        waits = await _ask(held, items)
        judged = [Judged(item_id=each.id, waits=at in waits) for at, each in enumerate(items)]
        async with held.work(HOLDS).transaction() as session:
            new = await hold(session, trip.id, judged)
    except CommandError as error:
        return Outcome(result=RunResult.FAILED, output=str(error))
    return Outcome(result=RunResult.DELIVER if new else RunResult.SILENT, output=f"Tasks that wait for home: {new}")


async def _ask(held: HeldRun, items: Sequence[Item]) -> set[int]:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415
    from jess.ai.client import ModelCalls  # noqa: PLC0415
    from jess.outside.gate import Gate  # noqa: PLC0415
    from jess.tools.loaded import Loaded, record_sources  # noqa: PLC0415 - tools use the commands

    async with held.record.transaction() as session:
        name = await assistant_name(session, get_settings().data.root)
        user_id = await require_user(session)
        await record_sources(session, held.id, Loaded(items={each.id for each in items}, untrusted=True))
    shown = await Gate(held).titles({each.id: each.title for each in items})
    model: Model = await ModelCalls(held.record.database, held.client).model(
        user_id, Purpose(Role.CLASSIFIER, run_id=held.id)
    )
    told = "\n".join(f"{at}. {shown[each.id]}" for at, each in enumerate(items))

    def problem(answer: WaitsForHome) -> str | None:
        unknown = [each for each in answer.waits if not 0 <= each < len(items)]
        return f"These are no task's number: {unknown}" if unknown else None

    answer = await structured(model, prompt("wait-for-home", name), f"The tasks:\n{told}", WaitsForHome, problem)
    return set(answer.waits)
