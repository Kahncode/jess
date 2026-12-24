"""The change marker of the routines that read calendars (tech §3.1): unchanged, their run is skipped."""

import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import select

from jess.commands.calendars.markers import calendar_changes, changes_marker
from jess.commands.runs.registry import Outcome, Routine, RunResult, register_routine
from jess.commands.runs.starting import try_routine
from jess.db.database import Database
from jess.db.models import Run
from jess.settings import JessSettings
from jess.worker.main import run_worker
from tests.event_waiting import NOW, Waiting, dentist, waiting_on_dentist
from tests.fake_calendar import ME


@pytest.fixture
async def waiting(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Waiting]:
    async with waiting_on_dentist(settings, database, user_id, tmp_path, monkeypatch) as waiting:
        yield waiting


async def _read_calendars(session: object) -> Outcome:  # noqa: ARG001
    return Outcome(result=RunResult.SILENT)


READER = register_routine(
    Routine(
        name="tests.events.reader",
        label="the calendar reader",
        script=_read_calendars,
        next_time=lambda after: after + timedelta(hours=1),
        sources=(calendar_changes(),),
    )
)


async def test_a_routine_reading_calendars_is_skipped_when_none_changed_and_runs_when_jess_cannot_tell(
    waiting: Waiting,
) -> None:
    copy, google = waiting.desk.copy, waiting.desk.google.events
    async with copy.database.transaction(user_id=copy.user) as session:
        await try_routine(session, READER.name)
    await run_worker(waiting.settings, wait=False, install_signal_handlers=False)

    async def next_run(hours: int, *, sync: bool = True) -> str:
        at = NOW + timedelta(hours=hours)
        if sync:
            await waiting.sync(at)
        await waiting.run_worker_at(at)
        async with copy.database.transaction(user_id=copy.user) as session:
            query = select(Run.status).where(Run.routine == READER.name).order_by(Run.started_at.desc(), Run.id.desc())
            return (await session.execute(query.limit(1))).scalar_one()

    assert await next_run(1) == "skipped"
    google.forget_tokens()  # a whole read, with new tokens
    assert await next_run(2) == "skipped"
    google.put(ME, dentist(description="Bring the X-rays"))
    assert await next_run(3) == "finished"
    assert await next_run(4) == "skipped"
    google.refuses[ME] = (403, {})
    assert await next_run(5) == "finished"
    google.refuses.clear()
    assert await next_run(6) == "finished"
    assert await next_run(7) == "skipped"
    assert await next_run(8, sync=False) == "finished"  # nothing was read for an hour


async def test_a_routine_names_the_calendars_it_reads(waiting: Waiting) -> None:
    copy = waiting.desk.copy
    ids = {each["name"]: UUID(each["id"]) for each in (await copy.period())["calendars"]}
    mine = next(UUID(each["id"]) for each in (await copy.period())["calendars"] if each["main"])
    other = next(each for each in ids.values() if each != mine)

    async def marker(*calendars: UUID) -> str | None:
        async with copy.database.transaction(user_id=copy.user) as session:
            return await changes_marker(session, calendars)

    before = await marker(mine), await marker(other)
    waiting.desk.google.events.put(ME, dentist(location="Rue Basse 7"))
    await waiting.sync(NOW + timedelta(minutes=2))
    after = await marker(mine), await marker(other)
    assert (after[0] != before[0], after[1] == before[1], None in before) == (True, True, False)
    assert await marker(mine, uuid.uuid7()) is None  # one that is gone
