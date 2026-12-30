"""What a run of a script came to, as a row of `runs` whose parent is the run that asked for it (tech §4.6)."""

from dataclasses import dataclass
from datetime import datetime
from uuid import uuid7

from sqlalchemy import func, insert, select

from jess.commands.runs.leases import HeldRun, RunKind
from jess.commands.runs.policy import signature
from jess.commands.runs.registry import RunResult
from jess.db.time_models import OUTPUT_LENGTH, Run
from jess.db.user import require_user


@dataclass(frozen=True)
class EndedScript:
    """The script as it was, when it started, and what came of it."""

    name: str
    version: str
    started: datetime
    # None: it was stopped
    outcome: RunResult | None
    said: str


async def record_script(held: HeldRun, did: EndedScript) -> None:
    async with held.record.transaction() as session:
        tainted = (await session.execute(select(Run.tainted).where(Run.id == held.id))).scalar_one()
        failed = did.outcome is RunResult.FAILED
        said = did.said.replace("\0", "")[:OUTPUT_LENGTH]
        values = {
            "id": uuid7(),
            "user_id": await require_user(session),
            "kind": RunKind.SCRIPT,
            "trigger": "run",
            "script": did.name,
            "script_version": did.version,
            "parent_run_id": held.id,
            "item_id": held.item_id,
            "status": "stopped" if did.outcome is None else "finished",
            "result": did.outcome,
            "output": said,
            "signature": signature(said) if failed else None,
            "tainted": tainted,
            "started_at": did.started,
            "finished_at": func.now(),
        }
        await session.execute(insert(Run).values(**values))
