"""The weekly review as Jess ships it (features §10, D125): the week it plans, and how it is added and turned on."""

from collections.abc import AsyncIterator
from datetime import date, datetime, time
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.commands import Actor, execute
from jess.commands.layer import ChangeSetRow, recording
from jess.commands.reviews.weeks import week_of
from jess.commands.routines.commands import ChangeRoutine, RemoveRoutine
from jess.commands.routines.rows import write_routine
from jess.commands.routines.schedule import AtTime, Follows, FollowsHours, Schedule
from jess.commands.routines.shipped import SHIPS, ship, shipped_routine
from jess.commands.routines.spec import BuiltInPart, Shipped
from jess.commands.settings import ChangeSettings
from jess.db.database import Database
from jess.settings import JessSettings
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
        return [each["id"] for each in await desk.rows("SELECT id FROM made_routines WHERE shipped = 'weekly_review'")]

    (routine_id,) = await shipped()
    await desk.plan.run(RemoveRoutine(routine_id=routine_id))
    async with desk.plan.work.transaction() as session:
        await ship(session)
    assert await shipped() == []


async def test_keeping_the_onboardings_card_turns_it_on_unless_you_turned_it_off_there(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path
) -> None:
    async with planning_desk(settings, database, user_id, tmp_path) as plan:

        async def review() -> dict[str, Any]:
            every = (await plan.api.api.get("/api/routines")).json()
            return next(each for each in every if each["shipped"] == "weekly_review")

        async def keep(*off: str) -> None:
            kept = await plan.api.write("/api/routines/keep-shipped", {"off": list(off)})
            assert kept.status_code == 200, kept.text

        # An instance set up before: the worker adds it, off
        async with plan.work.transaction() as session:
            await ship(session)
        routine = await review()
        assert not routine["is_on"]

        await keep(routine["id"])
        assert not (await review())["is_on"]
        await keep()
        assert (await review())["is_on"]
        # At its own time, with no run before it
        async with plan.work.transaction() as session:
            query = "SELECT w.due_at FROM wakes w JOIN routines r ON r.id = w.routine_id WHERE r.name = :name"
            due_at = (await session.execute(text(query), {"name": routine["runs_as"]})).scalar_one()
        assert due_at == datetime.fromisoformat(routine["usual_at"])


@pytest.mark.parametrize(
    "since",
    [({"coaching"}, False), ({"coaching", "review.goals"}, False), ({"coaching"}, True)],
    ids=["the release before", "before the goals", "changed"],
)
async def test_an_instance_set_up_before_gets_the_coaching_unless_you_changed_its_parts(
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    tmp_path: Path,
    since: tuple[set[str], bool],
) -> None:
    without, changed = since
    async with planning_desk(settings, database, user_id, tmp_path) as plan:

        async def parts() -> list[dict[str, Any]]:
            every = (await plan.api.api.get("/api/routines")).json()
            return next(each for each in every if each["shipped"] == "weekly_review")["parts"]

        async with plan.work.transaction() as session:
            # As an earlier release left it
            spec = SHIPS[Shipped.WEEKLY_REVIEW].spec
            left = tuple(each for each in spec.parts if getattr(each.part, "kind", None) not in without)
            async with recording(session, ChangeSetRow(actor=Actor.JESS, summary="Prepared the weekly review")):
                await write_routine(session, spec.model_copy(update={"parts": left}), None, Shipped.WEEKLY_REVIEW)
            if changed:
                review = await shipped_routine(session, Shipped.WEEKLY_REVIEW)
                assert review is not None
                # Without its goals, as it was before there were any
                parts_left = tuple(each for each in review.spec.parts if each.part != BuiltInPart(kind="review.goals"))
                fewer = review.spec.model_copy(update={"parts": parts_left})
                await execute(session, ChangeRoutine(routine_id=review.id, routine=fewer), actor=Actor.YOU)
        before = await parts()
        async with plan.work.transaction() as session:
            await ship(session)
        now = await parts()
        if changed:
            assert now == before
            return
        kinds = [each["part"]["kind"] for each in now]
        assert kinds[-2:] == ["coaching", "review.plan"]
        # Its other parts are the same rows
        assert [each for each in now if each["part"]["kind"] != "coaching"] == before

        # Taken out, it isn't added again
        async with plan.work.transaction() as session:
            review = await shipped_routine(session, Shipped.WEEKLY_REVIEW)
            assert review is not None
            fewer = [each for each in review.spec.parts if each.part != BuiltInPart(kind="coaching")]
            routine = review.spec.model_copy(update={"parts": tuple(fewer)})
            await execute(session, ChangeRoutine(routine_id=review.id, routine=routine), actor=Actor.YOU)
            await ship(session)
        assert await parts() == before
