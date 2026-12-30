"""The tool of a chat that hands long work to a run in the background (features §9b): that run reports in the chat."""

import re
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

from jess.commands.items.at_work import leave_to_agents
from jess.outside.sources import Whose, declare
from jess.tools.registry import CHAT_ONLY, Call, Result, tool

_ID = re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", re.IGNORECASE)
_SHORT = StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00\n]*$")


class HandOver(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # "Skis for ski week"
    title: Annotated[str, _SHORT]
    # All of what to do, with every detail it needs from the conversation
    task: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]
    # What it will make, as the title of a panel, in two or three words: "The comparison"
    makes: Annotated[str, _SHORT]


class HandedOver(BaseModel):
    started: bool = True


declare(HandedOver, Whose.YOURS)


@tool(
    "work_hand_over",
    "Hand a long piece of work to the background, so that the user can go on writing here. It doesn't see this"
    " conversation: write in `task` the whole of what to do, what you know already, the ids of the tasks it is about and"
    " what the result should be. `makes` names what comes out of it, in two or three words, as a title. Its result comes"
    " here by itself, later: end your reply without waiting for it. Never for what a few steps do,"
    " nor for a task with an agent_at_work: that agent has it.",
    HandOver,
    given_to=CHAT_ONLY,
    answers=HandedOver,
)
async def hand_over_work(call: Call, wanted: HandOver) -> Result:
    async with call.transaction() as session:
        # The tasks it is about are named by their ids in what it is told to do
        await leave_to_agents(session, {UUID(each) for each in _ID.findall(f"{wanted.title} {wanted.task}")})
    from jess.chat.work import Handed, hand_over  # noqa: PLC0415 - the loop of agents runs these tools

    await hand_over(call.held, Handed(wanted.title, wanted.task, wanted.makes))
    return Result(f"Handed over: {wanted.title}", HandedOver())
