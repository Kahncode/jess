"""
What a condition that watches a page, or a read of a service, keeps (tech §3.3), and how it is said.

The look is `jess.commands.watching`.
"""

from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.reminder_models import Condition, ConditionState

WATCH = "watch.script"
_SAID = 200
_OFTEN = {60: "hour", 24 * 60: "day", 7 * 24 * 60: "week"}


def plain_line(text: str) -> str:
    """On one line, without what can't be seen: the state then keeps its few KB."""
    return " ".join("".join(each if each.isprintable() else " " for each in text).split())


Line = Annotated[str, AfterValidator(plain_line)]


class WatchState(BaseModel):
    model_config = ConfigDict(frozen=True)
    # At the last look that worked: what it saw, in the page's words, and what its script asked to keep
    sees: Annotated[Line, Field(max_length=1_000)]
    keep: Annotated[str, Field(max_length=300)] = ""
    # Where the page was, once its redirects were followed. A page that leads elsewhere now, as to a sign-in, isn't it
    lands: str | None = None
    # The looks in a row that couldn't tell, and since when
    failures: int = 0
    failing_since: datetime | None = None
    # Of this breakage: it was mended or tried to be, and you were told
    mended: bool = False
    told: bool = False

    def works(self, sees: str, keep: str) -> WatchState:
        return WatchState(sees=sees, keep=keep, lands=self.lands)

    def fails(self, now: datetime) -> WatchState:
        since = self.failing_since or now
        return self.model_copy(update={"failures": self.failures + 1, "failing_since": since})


def watch_state(saved: str | None) -> WatchState | None:
    return None if saved is None else WatchState.model_validate_json(saved)


async def read_watch_state(session: AsyncSession, condition: Condition) -> WatchState | None:
    """None for a condition that watches nothing."""
    if condition.kind != WATCH:
        return None
    query = select(ConditionState.state).where(ConditionState.condition_id == condition.id)
    return watch_state((await session.execute(query)).scalar_one_or_none())


def broken_matter(condition_id: object) -> str:
    return f"conditions.broken:{condition_id}"


def shown(sees: str) -> str:
    return sees if len(sees) <= _SAID else f"{sees[: _SAID - 1]}…"


def happened(says: str, state: WatchState | None) -> str:
    """As a line: "The ski pass goes on sale: “Ski pass: on sale”."""
    said = f"{says[0].upper()}{says[1:]}"
    return f"{said}: “{shown(state.sees)}”" if state and state.sees else said


def how_often(minutes: int) -> str:
    """Such as "every hour", or "every 3 hours"."""
    if (whole := _OFTEN.get(minutes)) is not None:
        return f"every {whole}"
    return f"every {minutes // 60} hours" if minutes % 60 == 0 else f"every {minutes} minutes"


def looks(condition: Condition, state: WatchState | None) -> str:
    assert condition.every_min is not None  # noqa: S101 - the table's check
    line = f"I look {how_often(condition.every_min)}."
    return f"{line} Last I saw: “{shown(state.sees)}”." if state and state.sees else line
