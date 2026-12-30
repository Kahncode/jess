"""An item of yours repeating, in Paris, and the series' clock, which the test sets."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.create import example_item
from jess.commands.series import clock
from jess.commands.series.commands import AfterDone, OnSchedule, SetRepeat
from jess.commands.settings import ChangeSettings
from jess.db.series_models import Occurrence
from tests.items import run


class Clock:
    def __init__(self) -> None:
        self.at = datetime(2027, 1, 4, 12, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.at


def series_clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    """The series' clock, from now on the test's."""
    fixed = Clock()
    monkeypatch.setattr(clock, "now", fixed)
    return fixed


async def repeating(session: AsyncSession, title: str, repeat: OnSchedule | AfterDone) -> UUID:
    """An item of yours repeating, in Paris, your home zone."""
    await run(session, ChangeSettings(home_time_zone="Europe/Paris"))
    item_id = (await example_item(session, title)).id
    await run(session, SetRepeat(item_id=item_id, repeat=repeat))
    return item_id


async def rows(session: AsyncSession) -> dict[UUID, dict[str, Any]]:
    found = await session.scalars(select(Occurrence).execution_options(populate_existing=True))
    names = [column.name for column in Occurrence.__table__.columns]
    return {row.id: {name: getattr(row, name) for name in names} for row in found}
