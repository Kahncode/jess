"""
A model asked by the upkeep (tech §4.6): one typed answer at a time, with no tool, within the upkeep's own limit.

An answer that code can't use is asked for again, with why. What the limit or a failure held back waits for next time.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy import func, select

from jess.assistant import assistant_name
from jess.commands.costs.ledger import Purpose
from jess.commands.layer import CommandError
from jess.commands.models.roles import Role
from jess.commands.runs.leases import HeldRun
from jess.db.database import data_root
from jess.db.time_models import Run
from jess.db.user import require_user

NAME = "library.upkeep"
# In dollars, for the scripts and the skills of one time together. Your limit a month on the routine comes on top
MOST_EACH_TIME = Decimal(1)
TRIES = 3
REST = "The rest waits for the next time"


class UpkeepLimitError(CommandError):
    code = "upkeep_limit"

    def __init__(self) -> None:
        super().__init__(f"This reached the ${MOST_EACH_TIME} it may cost each time")


@dataclass(frozen=True)
class Asked[T: BaseModel]:
    # The name of its prompt
    prompt: str
    told: str
    answer: type[T]
    # What is wrong with an answer, before anything is tried with it. None: nothing
    problem: Callable[[T], str | None]


async def in_tries[T: BaseModel](held: HeldRun, asked: Asked[T], act: Callable[[T], Awaitable[str | None]]) -> bool:
    """Until `act` can do something with an answer: it says why it can't. False: with none of them."""
    from jess.ai.failures import AnswerCutError, InvalidOutputError  # noqa: PLC0415 - `jess.ai` uses the commands

    again = ""
    for _ in range(TRIES):
        try:
            answer = await _answer(held, asked, f"{asked.told}{again}")
        except AnswerCutError, InvalidOutputError:
            again = "\n\nYour last answer was cut, or didn't fit its type. Change less at once."
            continue
        if (why := await act(answer)) is None:
            return True
        again = f"\n\nYour last answer can't be used:\n{why}\n\nIt was:\n{answer.model_dump_json()}"
    return False


async def _answer[T: BaseModel](held: HeldRun, asked: Asked[T], told: str) -> T:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415
    from jess.ai.client import ModelCalls  # noqa: PLC0415

    async with held.record.transaction() as session:
        # Of both its runs, which write to one change set
        spent = select(func.coalesce(func.sum(Run.cost), 0)).where(Run.change_set_id == held.fence.change_set_id)
        if (await session.execute(spent)).scalar_one() >= MOST_EACH_TIME:
            raise UpkeepLimitError
        user, name = await require_user(session), await assistant_name(session, data_root(session))
    purpose = Purpose(Role.RESEARCH, routine=NAME, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(user, purpose)
    return await structured(model, prompt(asked.prompt, name), told, asked.answer, asked.problem)
