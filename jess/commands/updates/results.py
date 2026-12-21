"""
What each update did, as the updater reports it (tech §1.10): one line in Activity, and a row of the Updates history.

The updater sends each result until Jess has it, so a result Jess missed while down comes at the next run. Its id is
the updater's own: a result sent again is recorded once.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, StringConstraints
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.answering import DismissDecision
from jess.commands.decisions.effects import ActionRef
from jess.commands.decisions.views import DecisionState
from jess.commands.layer import Actor, execute, record_entry, record_failure
from jess.commands.updates.offers import MATTER_KEY, InstallUpdate, Notes, RunningVersion, Version
from jess.db.models import Decision
from jess.db.update_models import UpdateResult
from jess.db.user import require_user

type Outcome = Literal["updated", "rolled_back", "rollback_failed", "stopped", "failed"]


class ReportedResult(BaseModel):
    """One update's result: from which release to which, with the target's release notes as plain text."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    id: UUID
    outcome: Outcome
    version: Version
    from_version: RunningVersion
    notes: Notes = ""
    reason: Annotated[str, StringConstraints(max_length=2000)] | None = None
    happened_at: AwareDatetime


def _line(result: ReportedResult) -> str:
    """The result in Activity, as one line."""
    version, before = result.version, result.from_version
    return {
        "updated": f"Updated to {version}, from {before}",
        "rolled_back": f"{version} didn't start properly, so I went back to {before}",
        "rollback_failed": f"{version} didn't start, and going back to {before} failed: Jess is stopped",
        "stopped": f"The update to {version} stopped before anything changed",
        "failed": f"{version} wasn't installed",
    }[result.outcome]


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


async def _close_installed_card(session: AsyncSession, installed: str) -> None:
    """An open card about the installed version, or an older one, has nothing left to ask."""
    statement = select(Decision).where(Decision.matter_key == MATTER_KEY, Decision.state == DecisionState.OPEN)
    card = (await session.execute(statement)).scalar_one_or_none()
    action = ActionRef.model_validate(card.action).build() if card and card.action else None
    if card and isinstance(action, InstallUpdate) and _key(action.version) <= _key(installed):
        await execute(session, DismissDecision(decision_id=card.id, version=card.version), actor=Actor.SYSTEM)


async def record_result(session: AsyncSession, result: ReportedResult) -> bool:
    """Record the result, once: False when it was recorded already."""
    if (await session.execute(select(UpdateResult.id).where(UpdateResult.id == result.id))).first():
        return False
    line = _line(result)
    if result.outcome == "updated":
        change_set_id = await record_entry(session, actor=Actor.SYSTEM, summary=line)
        await _close_installed_card(session, result.version)
    else:
        failure = result.reason or line
        change_set_id = await record_failure(session, actor=Actor.SYSTEM, summary=line, failure=failure)
    await session.execute(
        insert(UpdateResult).values(
            **result.model_dump(), user_id=await require_user(session), change_set_id=change_set_id
        )
    )
    return True


class HistoryEntry(BaseModel):
    """A row of the Updates history: a result, or a version you skipped."""

    version: str
    at: datetime
    outcome: Outcome | Literal["skipped"]
    from_version: str | None
    notes: str
