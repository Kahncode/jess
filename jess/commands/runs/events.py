"""The ordered event log of a run (`run_events`), which its stream replays (tech §1.16)."""

import uuid
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import func, insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.run_models import RunEvent
from jess.db.user import require_user

# Two tools called at once number their events one after the other
_IN_TURN = text("SELECT pg_advisory_xact_lock(hashtextextended('run-events:' || :run_id, 0))")


# `tokens`: words of the reply. `restart`: those so far are taken back. `question`: a card waits for your answer.
# `read`: messages you sent meanwhile were read
type EventKind = Literal["status", "tool_call", "tokens", "restart", "question", "read"]


async def add_event(session: AsyncSession, run_id: UUID, kind: EventKind, data: dict[str, Any]) -> int:
    """Add an event at the end of the run's log. Its number, from 1."""
    await session.execute(_IN_TURN, {"run_id": str(run_id)})
    last = select(func.coalesce(func.max(RunEvent.seq), 0)).where(RunEvent.run_id == run_id)
    seq = (await session.execute(last)).scalar_one() + 1
    values = {"id": uuid.uuid7(), "user_id": await require_user(session), "run_id": run_id, "seq": seq}
    await session.execute(insert(RunEvent).values(**values, kind=kind, data=data))
    return seq
