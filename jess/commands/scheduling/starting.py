"""
What a new instance starts from: three windows, the rules of D85 on how full a day gets, and the one for travel days.

Written once, as the user is created, as rows like any other: you change or remove them, with undo. These values are
read nowhere else: what plans reads the rows.
"""

from typing import Any, Self

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Command, Done
from jess.commands.scheduling.kinds import (
    BreakPerHourRule,
    LimitDayRule,
    LimitTravelDayRule,
    LongestWithoutBreakRule,
    Parameters,
)
from jess.commands.scheduling.rules import NewRule, insert_rule
from jess.commands.scheduling.scope import Scope
from jess.commands.scheduling.windows import NewWindow, write_window
from jess.db.scheduling_models import SchedulingRule, Window


def _on(days: tuple[int, ...], starts: str, ends: str) -> list[dict[str, Any]]:
    return [{"day": day, "starts": starts, "ends": ends} for day in days]


_WINDOWS = {
    "Work": _on((0, 1, 2, 3, 4), "09:00", "18:00"),
    "Deep work": _on((0, 2), "09:00", "11:30"),
    "Personal": [*_on((0, 1, 2, 3, 4), "18:30", "21:30"), *_on((5, 6), "10:00", "20:00")],
}
_FOR_WORK = frozenset({"Work", "Deep work"})
_RULES: tuple[Parameters, ...] = (
    LimitDayRule(minutes=360),
    LimitTravelDayRule(minutes=120),
    LongestWithoutBreakRule(minutes=120, break_minutes=10),
    BreakPerHourRule(break_minutes=5),
)


class StartScheduling(Command[None]):
    """The windows and rules to start from. A name or a kind there is already is left as it is."""

    command = "scheduling.start"

    async def apply(self, session: AsyncSession) -> Done[None]:
        names = set((await session.execute(select(func.lower(Window.name)))).scalars())
        for name, weekly in _WINDOWS.items():
            if name.lower() not in names:
                window = {"name": name, "hours": {"weekly": weekly}, "work": name in _FOR_WORK}
                await write_window(session, NewWindow.model_validate(window))
        kinds = set((await session.execute(select(SchedulingRule.kind).where(Scope().matches()))).scalars())
        for parameters in _RULES:
            if parameters.kind not in kinds:
                await insert_rule(session, NewRule(parameters=parameters))
        return Done("Set windows and rules to start from. Change them in Schedule rules.", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls()
