"""
Checks, as code registers them (tech §3.3): a name, a polling interval, and a function returning `{fire, state}`.

A check reads what its condition names, and the state it saved at its last run: the last value it saw, a hash, a
status, a few KB at most. It decides in code whether that changed, and returns whether the condition fires and the
state to keep. Register each check once, at import; its name is stored with its conditions: never rename it.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.reminder_models import STATE_LENGTH, Condition


@dataclass(frozen=True)
class Checked:
    """What a check returns: whether its condition fires, and the state to keep for its next run."""

    fire: bool
    state: str | None
    # Its deadline moves there. None: it stays
    deadline: datetime | None = None


# The condition, the state the check saved last (None at first), and now
type Run = Callable[[AsyncSession, Condition, str | None, datetime], Awaitable[Checked]]


@dataclass(frozen=True)
class Check:
    name: str
    # How often it runs, at most, unless its condition says (`every_min`): a condition's own moment (`at`) and its deadline come sooner
    interval: timedelta
    run: Run


CHECKS: dict[str, Check] = {}


class StateTooLongError(ValueError):
    def __init__(self, name: str) -> None:
        super().__init__(f"The check {name} saved more than {STATE_LENGTH} characters of state")


def register_check(check: Check) -> Check:
    """Register a check under its name. Another one of the same name is refused."""
    if CHECKS.setdefault(check.name, check) is not check:
        msg = f"Two checks are named {check.name}"
        raise ValueError(msg)
    return check


async def run_check(session: AsyncSession, condition: Condition, saved: str | None, now: datetime) -> Checked:
    """Run the condition's check. A state longer than a few KB is refused: the check is wrong, not the condition."""
    check = CHECKS[condition.kind]
    checked = await check.run(session, condition, saved, now)
    if checked.state is not None and len(checked.state) > STATE_LENGTH:
        raise StateTooLongError(check.name)
    return checked


def next_check(condition: Condition, now: datetime) -> datetime:
    """When the condition is checked next: after its check's interval, or sooner at its own moment or deadline."""
    check = CHECKS.get(condition.kind)
    interval = check.interval if check else timedelta(hours=1)
    if condition.every_min is not None:
        interval = timedelta(minutes=condition.every_min)
    times = [now + interval]
    times += [moment for moment in (condition.at, condition.deadline) if moment is not None and moment > now]
    return min(times)
