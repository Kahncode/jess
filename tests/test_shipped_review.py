"""The weekly review as Jess ships it (features §10, D125): the week it plans, and how it is added and turned on."""

from collections.abc import AsyncIterator
from datetime import date, datetime, time
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.commands.reviews.weeks import week_of
from jess.commands.rituals.commands import RemoveRitual
from jess.commands.rituals.schedule import AtTime, Follows, FollowsHours, Schedule
from jess.commands.rituals.shipping import ship
from jess.commands.settings import ChangeSettings
from jess.db.database import Database
from jess.settings import JessSettings
from jess.worker.shipping import ship_pass
from tests.planning_desk import at, planning_desk
from tests.review_desk import ReviewDesk


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[ReviewDesk]:
    async with planning_desk(settings, database, user_id, tmp_path) as plan:
        yield await ReviewDesk.set_up(plan, monkeypatch)


WORK_ENDS = FollowsHours(follows=Follows.WORK_WEEK_END)
MONDAYS = AtTime(at=time(8), days=(0,))


@pytest.mark.parametrize(
    ("locale", "schedule", "when", "week"),
    [
        ("fr-BE", WORK_ENDS, at(25, 16), date(2026, 12, 28)),
        # Work that ends early in the week, or on its last day
        ("fr-BE", WORK_ENDS, at(22, 16), date(2026, 12, 28)),
        ("fr-BE", WORK_ENDS, at(27, 16), date(2026, 12, 28)),
        ("fr-BE", MONDAYS, at(28, 8), date(2026, 12, 28)),
        ("fr-BE", MONDAYS, at(26, 10), date(2026, 12, 28)),
        ("en-US", WORK_ENDS, at(25, 16), date(2026, 12, 27)),
        ("en-US", MONDAYS, at(28, 8), date(2026, 12, 27)),
        ("en-US", MONDAYS, at(26, 10), date(2026, 12, 27)),
    ],
)
async def test_it_plans_the_right_week(
    desk: ReviewDesk, locale: str, schedule: Schedule, when: datetime, week: date
) -> None:
    await desk.plan.run(ChangeSettings(locale=locale))
    async with desk.plan.work.transaction() as session:
        assert await week_of(session, schedule, when) == week


async def test_it_is_shipped_once_and_you_may_remove_it(desk: ReviewDesk) -> None:
    async def shipped() -> list[UUID]:
        return [each["id"] for each in await desk.rows("SELECT id FROM rituals WHERE shipped IS NOT NULL")]

    (ritual_id,) = await shipped()
    await desk.plan.run(RemoveRitual(ritual_id=ritual_id))
    async with desk.plan.work.transaction() as session:
        await ship(session)
    assert await shipped() == []


async def test_keeping_the_onboardings_card_turns_it_on_unless_you_turned_it_off_there(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path
) -> None:
    async with planning_desk(settings, database, user_id, tmp_path) as plan:
        # An instance set up before: the worker's start adds it, off
        assert await ship_pass(database)
        (ritual,) = (await plan.api.api.get("/api/rituals")).json()
        assert (ritual["shipped"], ritual["is_on"]) == ("weekly_review", False)

        async def tried(**body: Any) -> int:  # noqa: ANN401
            kept = await plan.api.write("/api/onboarding/confirm", {"key": "routines"} | body)
            assert kept.status_code == 200, kept.text
            async with plan.work.transaction() as session:
                query = text("SELECT count(*) FROM runs WHERE routine = :name")
                return (await session.execute(query, {"name": ritual["routine"]})).scalar_one()

        assert await tried(without=[ritual["id"]]) == 0
        assert await tried() == 1
