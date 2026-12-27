"""The condition "a reply arrived on this thread" (tech §3.3), on a reminder: what fires it, and what moves its deadline."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.conditions.polling import claim_conditions
from jess.commands.series import clock
from jess.db.database import Database
from jess.settings import JessSettings
from tests.conftest import write_headers
from tests.mail_follow_desk import AWAY, Following
from tests.mail_replies_desk import replies_desk
from tests.mail_sorting_desk import read


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Following]:
    async with replies_desk(settings, database, user_id, tmp_path, monkeypatch) as replies:
        yield Following(replies.mail, monkeypatch)


async def _remind(desk: Following, thread: str) -> dict[str, Any]:
    """In a week at the latest."""
    on = {"kind": "mail.replied", "connection_id": str(desk.mail.account), "thread_id": thread}
    deadline = (datetime.now(UTC) + timedelta(days=7)).isoformat()
    when = {"kind": "condition", "condition": on, "deadline": deadline}
    path = f"/api/items/{await desk.item('Order the floor')}/reminders"
    made = await desk.mail.jess.api.post(path, json={"when": when}, headers=write_headers())
    assert made.is_success, made.text
    return made.json()["value"]["condition"]


async def _check(desk: Following, condition: dict[str, Any], *, days: float = 0) -> Any:  # noqa: ANN401
    """Its check runs, this many days from now."""
    now = datetime.now(UTC) + timedelta(days=days)
    desk.monkeypatch.setattr(clock, "now", lambda: now)
    async with desk.mail.session() as session:
        assert await claim_conditions(session, now, 10) == 1
    await desk.mail.work()
    desk.monkeypatch.setattr(clock, "now", lambda: datetime.now(UTC))
    query = "SELECT fired_by, deadline FROM conditions WHERE id = :id"
    return (await desk.mail.run(query, id=UUID(condition["id"]))).one()


async def test_an_answer_fires_it_and_an_earlier_one_does_not(desk: Following) -> None:
    thread = desk.send()
    desk.answer(thread, "Which plan?")
    await desk.poll()
    condition = await _remind(desk, thread)
    assert condition["waits"] == {"said": "someone answers “The floor”", "untrusted": True, "unread": False}
    assert (await _check(desk, condition)).fired_by is None
    desk.answer(thread, at=datetime.now(UTC) + timedelta(seconds=1))
    await desk.poll()
    assert (await _check(desk, condition, days=1)).fired_by == "check"


async def test_someone_away_moves_its_deadline_to_the_morning_after_they_are_back(desk: Following) -> None:
    thread = desk.send()
    await desk.poll()
    condition = await _remind(desk, thread)
    back = datetime.now(UTC).date() + timedelta(days=20)
    desk.answer(thread, "I am away.", headers=AWAY, at=datetime.now(UTC) + timedelta(seconds=1))
    await desk.poll()
    await desk.mail.wake(read({"back_on": back.isoformat()}))
    moved = await _check(desk, condition, days=8)
    assert (moved.fired_by, moved.deadline.date()) == (None, back + timedelta(days=1))
    assert (await _check(desk, condition, days=22)).fired_by == "deadline"
