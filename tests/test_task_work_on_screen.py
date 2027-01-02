"""What the screens show of Jess's work on a task (features §9): beside its cards, and on the task, live."""

from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands.items.change import ChangeItem
from jess.db.database import Database
from jess.settings import JessSettings
from tests.chat_desk import ChatDesk
from tests.task_desk import beside, do, ends, given
from tests.test_chat_steering import WHICH
from tests.work_desk import found, work, work_desk

FOUND = "1. The first\n2. The second"


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[ChatDesk]:
    async with work_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


async def test_finished_work_with_a_choice_left_says_so_and_what_it_made_is_on_the_task(desk: ChatDesk) -> None:
    desk.outside.answers = [ends("needs_you", FOUND, question=WHICH, ready=True)]
    item_id = await given(desk, "Book the hall")
    await work(desk)
    assert await beside(desk) == [("ready", FOUND)]
    assert (await desk.read(f"/items/{item_id}"))["jess_made"]["text"] == FOUND


async def test_paused_on_a_task_says_since_when_and_each_change_of_its_work_reaches_the_open_apps(
    desk: ChatDesk,
) -> None:
    desk.outside.answers = [ends("done", FOUND)]
    item_id = await given(desk, "Find three examples")
    await work(desk)
    told = "SELECT count(*) > 1 FROM events WHERE tables = ARRAY['item_work']"
    assert await found(desk, told) == [(True,)]

    assert (await desk.read(f"/items/{item_id}"))["jess_paused_since"] is None
    await do(desk, ChangeItem(item_id=item_id, jess_paused=True))
    ((paused_at,),) = await found(desk, "SELECT created_at FROM change_sets ORDER BY id DESC LIMIT 1")
    since = (await desk.read(f"/items/{item_id}"))["jess_paused_since"]
    assert datetime.fromisoformat(since) == paused_at
