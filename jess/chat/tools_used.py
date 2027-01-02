"""What the tools of a reply, and of the runs behind it, did and opened."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.chat.runs_of import runs_behind
from jess.db.run_models import ToolCall
from jess.outside.markers import unmarked
from jess.tools.code import code_of


class ToolUsed(BaseModel):
    tool: str
    status: Literal["running", "done", "refused", "failed"]
    # In a few words, or the code of what refused it
    said: str | None
    # The code it ran, and what that printed: maybe someone else's words
    code: str | None
    output: str | None


async def tools_used(session: AsyncSession, chat_id: UUID) -> dict[UUID, list[ToolUsed]]:
    """By the turn or the work: what it called, and what the runs behind it did, in order."""
    behind = runs_behind(chat_id)
    calls = select(behind.c.said_by, ToolCall).join(ToolCall, ToolCall.run_id == behind.c.id).order_by(ToolCall.id)
    tools: dict[UUID, list[ToolUsed]] = {}
    for turn_id, call in (await session.execute(calls)).all():
        used = ToolUsed.model_validate(
            {"tool": call.tool, "status": call.status, "said": call.result or call.refusal}
            | {"code": code_of(call.tool, call.arguments), "output": call.output and unmarked(call.output)}
        )
        tools.setdefault(turn_id, []).append(used)
    return tools


async def views_opened(session: AsyncSession, chat_id: UUID) -> dict[UUID, str]:
    """By the turn: the address the last of its tools opened."""
    behind = runs_behind(chat_id)
    calls = select(behind.c.said_by, ToolCall.opens).join(ToolCall, ToolCall.run_id == behind.c.id)
    calls = calls.where(ToolCall.opens.is_not(None)).order_by(ToolCall.id)
    return {turn_id: opens for turn_id, opens in (await session.execute(calls)).all() if opens}
