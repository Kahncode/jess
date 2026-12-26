"""The tool that asks you something (tech §4.1): its card is in the Inbox, and the model goes on with your answer."""

import uuid
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict
from sqlalchemy import select

from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import QuestionPayload
from jess.commands.runs.questions import Asked, question
from jess.db.time_models import Run
from jess.tools.registry import NOT_SUB_RUNS, Call, Result, tool

ASK_USER = "ask_user"


class AskUser(BaseModel):
    model_config = ConfigDict(extra="forbid")
    card: QuestionPayload
    # Only when a later answer would be too late
    decide_by: AwareDatetime | None = None


class AskedCard(BaseModel):
    decision_id: UUID


@tool(
    ASK_USER,
    "Ask the user one question, with a card, and wait for the answer. Only for what you can't find out or decide"
    " yourself. choose: two to four full answers; confirm: two sides, each with its own label; fill_in: one value."
    " Never for an approval, and never for a password or a key.",
    AskUser,
    given_to=NOT_SUB_RUNS,
    answers=AskedCard,
    commands=(RaiseDecision,),
    waits=True,
)
async def ask(call: Call, asked: AskUser) -> Result:
    async with call.transaction() as session:
        run = (await session.execute(select(Run.chat_id, Run.item_id).where(Run.id == call.held.id))).one()
    about = Asked(run_id=call.held.id, chat_id=run.chat_id)
    command = question(asked.card, about, f"run:{uuid.uuid7()}", item_id=run.item_id, decide_by=asked.decide_by)
    card = (await call.execute(command)).value
    assert card is not None  # noqa: S101 - a new matter is always raised
    return Result(f"Asked: {asked.card.title}", AskedCard(decision_id=card.id), card.id)
