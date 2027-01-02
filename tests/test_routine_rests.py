"""A routine's part whose models all rest (tech §4.3, D212): it waits for the first to be back."""

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands.runs.parking import go_on_rested
from jess.db.database import Database
from jess.jobs import defer
from jess.settings import JessSettings
from tests.fake_openrouter import calls
from tests.routine_desk import RoutineDesk, own, routine_desk
from tests.test_routines import states


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[RoutineDesk]:
    async with routine_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


async def test_a_part_whose_models_rest_holds_those_after_it_until_one_is_back(desk: RoutineDesk) -> None:
    desk.chats.outside.answers = [503, calls("final_result", text="Two calls"), calls("final_result", text="Go out")]
    made = await desk.add(own("Waiting", "What waits?"), own("After", "And then?"))
    assert states(await desk.run(made)) == [("Waiting", "working"), ("After", "working")]
    assert len(desk.chats.outside.calls) == 1

    await desk.chats.models.back()
    (part,) = await desk.rows("SELECT part_run_id FROM routine_run_parts WHERE part_run_id IS NOT NULL")
    async with desk.chats.work.transaction() as session:
        await defer(session, go_on_rested, run_id=str(part["part_run_id"]))
    await desk.work()

    (run,) = await desk.shown(made)
    assert states(run) == [("Waiting", "shown"), ("After", "shown")]
