"""
What happens around a run's script (tech §3.1): the preflight, the skip when nothing changed, and the retries.

- **Preflight:** what the routine needs (its script, and what it declares) is checked first: one missing blocks it.
- **Skip:** a routine whose every source has a change marker, all unchanged since its last run, which worked, is
  skipped: its script doesn't run.
- **Retries:** a failed run is tried again after 30 s, 1 min, 5 min, 15 min, then 60 min, never later than its next
  time; after that, at its next time only.
- **Signatures:** a failure's output, without what changes between tries (ids, times, numbers), hashed: failures with
  one signature are one problem.
"""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import ColumnElement, and_, func, literal_column, not_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.runs.registry import Routine, RunResult
from jess.db.time_models import Run
from shared.core.logging import get_logger

BACKOFF = (
    timedelta(seconds=30),
    timedelta(minutes=1),
    timedelta(minutes=5),
    timedelta(minutes=15),
    timedelta(minutes=60),
)
# The results of a run that worked: the last run's, for a skip
WORKED = (RunResult.DELIVER.value, RunResult.SILENT.value, RunResult.PROGRESS.value)

_CHANGING = [
    re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"),
    re.compile(r"\b0x[0-9a-fA-F]+\b"),
    re.compile(r"\b(?=[0-9a-fA-F]*\d)[0-9a-fA-F]{8,}\b"),
    re.compile(r"\d+"),
]
_SPACES = re.compile(r"\s+")


def signature(output: str) -> str:
    """The failure's signature: its output without ids, times or numbers, hashed."""
    normalised = output
    for pattern in _CHANGING:
        normalised = pattern.sub("#", normalised)
    normalised = _SPACES.sub(" ", normalised).strip()
    return hashlib.sha256(normalised.encode()).hexdigest()[:16]


async def preflight(session: AsyncSession, routine: Routine | None) -> list[str]:
    """What the routine needs and doesn't have, in plain words: none when it may run. A check that fails says no."""
    if routine is None:
        return ["its script"]
    missing = []
    for need in routine.needs:
        try:
            async with session.begin_nested():
                present = await need.present(session)
        except Exception as error:  # noqa: BLE001 - fail closed: a need that can't be checked is missing
            get_logger().warning("A routine's need could not be checked", routine=routine.name, error=repr(error))
            present = False
        if not present:
            missing.append(need.what)
    return missing


async def sources_digest(session: AsyncSession, routine: Routine) -> str | None:
    """The markers of the routine's sources, hashed; None when it has none, or one of them can't tell."""
    if not routine.sources:
        return None
    markers: dict[str, str] = {}
    for source in routine.sources:
        try:
            async with session.begin_nested():
                marker = await source.marker(session)
        except Exception as error:  # noqa: BLE001 - a marker that can't be read never skips a run
            get_logger().warning("A source's marker could not be read", routine=routine.name, error=repr(error))
            return None
        if marker is None:
            return None
        markers[source.name] = marker
    return hashlib.sha256(json.dumps(markers, sort_keys=True).encode()).hexdigest()


async def unchanged_since_it_worked(session: AsyncSession, run: Run, digest: str | None) -> bool:
    """Whether the routine's last run before this one worked, or was skipped, with the same markers."""
    if digest is None:
        return False
    statement = (
        select(Run.status, Run.result, Run.sources_digest)
        .where(Run.routine == run.routine, Run.id != run.id, Run.status.in_(("finished", "skipped", "blocked")))
        .order_by(Run.started_at.desc(), Run.id.desc())
        .limit(1)
    )
    last = (await session.execute(statement)).first()
    if last is None or last.sources_digest != digest:
        return False
    return last.status == "skipped" or (last.status == "finished" and last.result in WORKED)


@dataclass(frozen=True)
class Streak:
    """The failed runs in a row of a routine, up to its last: how many, and the first."""

    count: int
    first_id: UUID
    first_at: datetime


async def failed_in_a_row(session: AsyncSession, routine: str, with_signature: str | None = None) -> Streak | None:
    """
    The routine's last runs from its wake that failed in a row, with this signature if given; None if its last didn't.

    Runs interrupted, skipped or blocked don't count, and don't break the streak.
    """
    wake_runs = and_(Run.routine == routine, Run.trigger == "wake", Run.status == "finished")
    failed: ColumnElement[bool] = Run.result == RunResult.FAILED.value
    if with_signature is not None:
        failed = and_(failed, Run.signature == with_signature)
    other = select(func.max(Run.started_at)).where(wake_runs, not_(failed))
    after = func.coalesce(other.scalar_subquery(), literal_column("'-infinity'::timestamptz"))
    statement = (
        select(Run.id, Run.started_at, func.count().over())
        .where(wake_runs, failed, Run.started_at > after)
        .order_by(Run.started_at, Run.id)
        .limit(1)
    )
    first = (await session.execute(statement)).first()
    return None if first is None else Streak(count=first[2], first_id=first[0], first_at=first[1])


def next_due(
    routine: Routine | None, *, failures: int, after: datetime, since: datetime | None = None
) -> datetime | None:
    """
    When the routine runs next, after a run that ended at `after`, the `failures`-th failed in a row (or 0).

    Its next time is the one after `since`, when later: the time a moved run was moved from.
    """
    scheduled = routine.next_time(after if since is None else max(after, since)) if routine else None
    if not 1 <= failures <= len(BACKOFF):
        return scheduled
    retry = after + BACKOFF[failures - 1]
    return retry if scheduled is None else min(retry, scheduled)
