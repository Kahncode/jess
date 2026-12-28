"""When you last spoke, how long someone takes to answer, and keeping in touch (features §13, §16c; tech §2.2)."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from httpx2 import AsyncClient
from sqlalchemy import select

from jess.commands.people.answering import usual_wait
from jess.commands.people.history import note_mail
from jess.commands.people.in_touch import catch_up
from jess.commands.reminders.commands import KIND
from jess.commands.runs.starting import Restart, claim_due_wakes
from jess.commands.series import clock
from jess.commands.settings import ChangeSettings
from jess.db.database import Database
from jess.db.models import Decision
from jess.providers.mail import EmailRef, Headers, Person
from jess.settings import DataSettings, JessSettings, WorkerSettings
from jess.worker.main import run_worker
from tests.brain_desk import data_folder, ok
from tests.calendar_copy import NOW, Copy
from tests.conftest import ScratchDatabase, write_headers
from tests.connected_jess import connected_jess
from tests.fake_calendar import ME, event
from tests.items import run

MARTA = "marta@example.com"
UP = Restart.of(WorkerSettings(), up_since=datetime(2026, 1, 1, tzinfo=UTC))
# In Brussels (UTC+1), far ahead of the database's own clock
SPOKE = datetime(2090, 1, 2, 15, tzinfo=UTC)
DUE = datetime(2090, 2, 1, 8, tzinfo=UTC)


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    root = DataSettings(root=data_folder(tmp_path))
    return migrated_database.settings().model_copy(update={"data": root})


@pytest.fixture
async def copy(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Copy]:
    async with connected_jess(settings, database, user_id, tmp_path) as jess:
        yield await Copy.connect(jess, database, user_id)


async def write(api: AsyncClient, method: str, route: str, **body: Any) -> Any:  # noqa: ANN401
    return ok(await api.request(method, f"/api{route}", json=body, headers=write_headers()))


async def _marta(api: AsyncClient) -> str:
    marta = (await write(api, "POST", "/people", name="Marta"))["value"]["id"]
    await write(api, "POST", f"/people/{marta}/addresses", channel="email", address="Marta@example.com")
    return marta


async def test_a_meeting_counts_once_it_ended_unless_canceled_or_declined(copy: Copy) -> None:
    def meeting(name: str, day: int, theirs: str = "accepted", yours: str = "accepted") -> dict[str, Any]:
        guests = [{"email": ME, "responseStatus": yours}, {"email": MARTA, "responseStatus": theirs}]
        at = f"2026-12-{day}T09"
        return event(name, f"{at}:00:00Z", f"{at}:30:00Z", attendees=guests)

    marta, events = await _marta(copy.jess.api), copy.jess.google.events
    events.put(
        ME,
        meeting("Met", 20, theirs="needsAction"),
        meeting("They declined", 21, theirs="declined"),
        meeting("You declined", 22, yours="declined"),
        meeting("Canceled after", 23),
        meeting("To come", 25),
    )

    async def history() -> list[str]:
        read = ok(await copy.jess.api.get(f"/api/people/{marta}/history"))
        last = ok(await copy.jess.api.get(f"/api/people/{marta}"))["last_contact"]
        assert last == read["last_contact"] == (read["contacts"][0]["at"] if read["contacts"] else None)
        # The name goes with the event, once the copy no longer has it
        assert all(each["title"] == each["event_id"] for each in read["contacts"])
        return [each["event_id"] for each in read["contacts"]]

    await copy.sync()
    assert await history() == ["Canceled after", "Met"]

    events.delete(ME, "Canceled after")
    await copy.sync(NOW + timedelta(minutes=2))
    assert await history() == ["Met"]
    await copy.sync(NOW + timedelta(days=1))
    assert await history() == ["To come", "Met"]


def test_the_usual_answer_is_the_middle_one_from_your_first_unanswered_email() -> None:
    def emails(*waits: int) -> list[tuple[str, datetime, str]]:
        """Three emails in each thread: yours, one you add an hour later, and their answer."""
        return [
            each
            for n, wait in enumerate(waits)
            for each in (
                (f"{n}", SPOKE, "sent"),
                (f"{n}", SPOKE + timedelta(hours=1), "sent"),
                (f"{n}", SPOKE + timedelta(hours=wait), "received"),
            )
        ]

    assert usual_wait(emails(2, 90, 5)) == timedelta(hours=5)
    assert usual_wait(emails(2, 90)) is None
    # Theirs that answer nothing, and yours still waiting
    more = [("a", SPOKE, "received"), ("a", SPOKE + timedelta(days=9), "sent")]
    assert usual_wait(emails(2, 90) + more) is None


async def test_a_follow_up_comes_once_when_due_and_a_contact_moves_it(
    api: AsyncClient, settings: JessSettings, database: Database, user_id: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def at(now: datetime) -> list[str]:
        """The worker, at that time. The lines of the reminders' cards, open ones only."""
        monkeypatch.setattr(clock, "now", lambda: now)
        async with database.transaction(user_id=user_id) as session:
            await catch_up(session, now)
        soon = now + timedelta(minutes=1)
        monkeypatch.setattr(clock, "now", lambda: soon)
        # Its condition comes true, then its reminder is due
        for _ in range(2):
            async with database.transaction(user_id=user_id) as session:
                await claim_due_wakes(session, soon, UP)
            await run_worker(settings, wait=False, install_signal_handlers=False)
        async with database.transaction(user_id=user_id) as session:
            query = select(Decision).where(Decision.kind == KIND, Decision.state == "open")
            return [each.payload["line"] for each in (await session.execute(query)).scalars()]

    async def spoke(when: datetime, number: int) -> None:
        async with database.transaction(user_id=user_id) as session:
            ref, to = EmailRef(f"{number}", f"{number}"), (Person(MARTA),)
            headers = Headers(ref, when, None, to, (), "Hi", sent=True, follows=False, automatic=False)
            await note_mail(session, "1001", [headers])

    monkeypatch.setattr(clock, "now", lambda: SPOKE)
    async with database.transaction(user_id=user_id) as session:
        await run(session, ChangeSettings(home_time_zone="Europe/Brussels"))
    await write(api, "POST", "/spaces", name="Work")
    marta = await _marta(api)
    await spoke(SPOKE, 1)
    rhythm = (await write(api, "PUT", f"/people/{marta}/keep-in-touch", every_days=30))["value"]["keep_in_touch"]
    assert rhythm == {"every_days": 30, "next_on": "2090-02-01", "item_id": None}

    assert await at(DUE - timedelta(minutes=1)) == []
    asked = ["You were last in touch on 02/01/2090."]
    assert await at(DUE) == asked
    assert await at(DUE + timedelta(days=40)) == asked

    # You write to them: it goes, and the next one is counted from there
    await spoke(DUE + timedelta(days=41), 2)
    assert await at(DUE + timedelta(days=41)) == []
    # Before that one is due, they answer
    await spoke(DUE + timedelta(days=60), 3)
    assert await at(DUE + timedelta(days=72)) == []
    assert len(await at(DUE + timedelta(days=90))) == 1


async def test_only_a_follow_up_you_closed_yourself_counts_as_being_in_touch(
    api: AsyncClient, database: Database, user_id: UUID
) -> None:
    """You may have called them. By the real clock, as the database writes when it was closed."""
    now = datetime.now(UTC)
    await write(api, "POST", "/spaces", name="Work")
    marta = await _marta(api)
    async with database.transaction(user_id=user_id) as session:
        ref = EmailRef("1", "1")
        spoke = Headers(ref, now - timedelta(days=40), Person(MARTA), (), (), "Hi", False, False, False)  # noqa: FBT003
        await note_mail(session, "1001", [spoke])
    await write(api, "PUT", f"/people/{marta}/keep-in-touch", every_days=30)

    async def rhythm() -> dict[str, Any]:
        async with database.transaction(user_id=user_id) as session:
            await catch_up(session, datetime.now(UTC))
        return ok(await api.get(f"/api/people/{marta}"))["keep_in_touch"]

    async def follow_up() -> str | None:
        return (await rhythm())["item_id"]

    # Jess closes it when a longer rhythm makes it needless: still counted from the last contact
    assert await follow_up() is not None
    changed = await write(api, "PUT", f"/people/{marta}/keep-in-touch", every_days=60)
    longer = await rhythm()
    assert longer == changed["value"]["keep_in_touch"] | {"item_id": None}
    assert longer["next_on"] == (now + timedelta(days=20)).date().isoformat()
    await write(api, "PUT", f"/people/{marta}/keep-in-touch", every_days=30)

    first = await follow_up()
    assert first is not None
    assert await follow_up() == first
    await write(api, "POST", f"/items/{first}/complete")
    assert await follow_up() is None
