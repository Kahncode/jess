"""
What became of each script that broke, as rows of `script_repairs`: bookkeeping, in no change set.

The same work, by the script and what it was given, isn't tried again while its card is open, nor once you said to leave
it out. A script that is given nothing has no "this one": left out, it is for that time alone.
"""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID, uuid7

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import DecisionState
from jess.db.models import Decision
from jess.db.repair_models import ScriptRepair
from jess.db.user import require_user

LEAVE_OUT = "leave_out"


@dataclass(frozen=True)
class Work:
    """What the script was doing: the same given again is the same work."""

    script: str
    version: str
    given: Mapping[str, Any]

    @property
    def digest(self) -> str:
        said = json.dumps([self.script, self.given], sort_keys=True)
        return hashlib.sha256(said.encode()).hexdigest()


@dataclass(frozen=True)
class Held:
    """Work that isn't done: its card waits for you, or you left it out."""

    why: Literal["asked", "left_out"]
    decision_id: UUID


async def held_back(session: AsyncSession, work: Work) -> Held | None:
    """None: it may run. A script that changed since may do better."""
    query = (
        select(Decision)
        .join(ScriptRepair, ScriptRepair.decision_id == Decision.id)
        .where(ScriptRepair.script == work.script, ScriptRepair.digest == work.digest)
        .where(ScriptRepair.version == work.version)
        .order_by(ScriptRepair.id.desc())
        .limit(1)
    )
    if (card := (await session.execute(query)).scalar_one_or_none()) is None:
        return None
    if card.state == DecisionState.OPEN:
        return Held("asked", card.id)
    left_out = card.state == DecisionState.ANSWERED and (card.answer or {}).get("option") == LEAVE_OUT
    return Held("left_out", card.id) if left_out and work.given else None


async def begin(  # noqa: PLR0913 - what broke, and where
    session: AsyncSession,
    work: Work,
    run_id: UUID,
    *,
    repair_id: UUID | None = None,
    rule_id: UUID | None = None,
    kept: dict[str, Any] | None = None,
) -> UUID:
    """`kept`: what a planning rule was asked, to ask it again."""
    repair_id = repair_id or uuid7()
    values = {"script": work.script, "version": work.version, "digest": work.digest, "state": "mending"}
    values |= {"run_id": run_id, "rule_id": rule_id, "given": kept, "user_id": await require_user(session)}
    await session.execute(insert(ScriptRepair).values(id=repair_id, **values))
    return repair_id


async def end(  # noqa: PLR0913 - how it ended
    session: AsyncSession,
    repair_id: UUID,
    state: Literal["mended", "stuck", "ended"],
    *,
    tries: int = 0,
    version: str | None = None,
    decision_id: UUID | None = None,
) -> None:
    values: dict[str, Any] = {"state": state, "tries": tries, "decision_id": decision_id, "ended_at": func.now()}
    if version is not None:
        values["version"] = version
    await session.execute(update(ScriptRepair).where(ScriptRepair.id == repair_id).values(**values))
