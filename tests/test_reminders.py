"""Reminders and conditions (features §3, §8; tech §3.3, §3.4, D57): each arrives once, on time or late, never lost."""

from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID

import pytest
from httpx2 import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.specs import ItemStatusIs, OnCondition
from jess.commands.decisions.answering import AnswerDecision
from jess.commands.decisions.beside import ReminderBeside
from jess.commands.decisions.inbox import read_inbox_beside
from jess.commands.decisions.templates import ChooseAnswer
from jess.commands.items.change import ChangeItem
from jess.commands.items.common import Preset, Status
from jess.commands.items.create import example_item
from jess.commands.items.lifecycle import Complete
from jess.commands.reminders.commands import KIND, AddReminder
from jess.commands.reminders.views import At, BeforeDue, ReminderWhen
from jess.commands.runs.starting import Restart, claim_due_wakes
from jess.commands.series import clock
from jess.commands.series.commands import OnSchedule, SetRepeat
from jess.commands.settings import ChangeSettings
from jess.db.database import Database
from jess.db.models import Decision, Item
from jess.db.reminder_models import ConditionState
from jess.db.series_models import Occurrence, Series
from jess.settings import JessSettings, WorkerSettings
from jess.worker.main import run_worker
from tests.conftest import write_headers
from tests.items import item, run

# Mon 02/01/2090, in Paris (UTC+1): far enough ahead that no wake is ever written in the past by the database's clock
MONDAY = datetime(2090, 1, 2, 11, tzinfo=UTC)
AT_1430 = datetime(2090, 1, 2, 13, 30, tzinfo=UTC)
FRIDAY = datetime(2090, 1, 6, 8, tzinfo=UTC)
UP = Restart.of(WorkerSettings(), up_since=datetime(2026, 1, 1, tzinfo=UTC))  # up for long: no catch-ups


class Clock:
    def __init__(self) -> None:
        self.at = MONDAY

    def __call__(self) -> datetime:
        return self.at


@pytest.fixture
def now(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fixed = Clock()
    monkeypatch.setattr(clock, "now", fixed)
    return fixed


class Jess:
    """The time engine as the worker runs it, at the test's time."""

    def __init__(self, settings: JessSettings, database: Database, user_id: UUID, now: Clock) -> None:
        self.settings, self.database, self.user_id, self.now = settings, database, user_id, now

    async def runs_at(self, at: datetime) -> int:
        """Claim what is due at `at` and run its jobs. Return how many wakes it claimed."""
        self.now.at = at
        async with self.database.transaction(user_id=self.user_id) as session:
            claimed = await claim_due_wakes(session, at, UP)
        await run_worker(self.settings, wait=False, install_signal_handlers=False)
        return claimed

    async def cards(self) -> list[Decision]:
        async with self.database.transaction(user_id=self.user_id) as session:
            query = select(Decision).where(Decision.kind == KIND).order_by(Decision.created_at)
            return list((await session.execute(query)).scalars())


@pytest.fixture
async def jess(settings: JessSettings, database: Database, user_id: UUID, now: Clock) -> Jess:
    async with database.transaction(user_id=user_id) as session:
        await run(session, ChangeSettings(home_time_zone="Europe/Paris"))
    return Jess(settings, database, user_id, now)


async def remind(jess: Jess, title: str, when: ReminderWhen, **fields: object) -> UUID:
    async with jess.database.transaction(user_id=jess.user_id) as session:
        item_id = (await example_item(session, title, **fields)).id
        await run(session, AddReminder(item_id=item_id, when=when))
    return item_id


def lines(cards: list[Decision]) -> list[tuple[str, str]]:
    return [(card.payload["title"], card.payload["line"]) for card in cards]


async def test_a_reminder_raises_its_card_at_its_time_once(jess: Jess) -> None:
    await remind(jess, "Call the bank", At(at=AT_1430))

    await jess.runs_at(AT_1430 - timedelta(seconds=1))
    assert await jess.cards() == []
    await jess.runs_at(AT_1430)
    await jess.runs_at(AT_1430 + timedelta(minutes=1))

    assert lines(await jess.cards()) == [("Call the bank", "You asked for 14:30.")]


async def test_a_reminder_due_while_jess_was_offline_arrives_once_saying_so(jess: Jess) -> None:
    await remind(jess, "Call the bank", At(at=AT_1430))

    back = datetime(2090, 1, 2, 15, 5, tzinfo=UTC)
    await jess.runs_at(back)
    await jess.runs_at(back + timedelta(minutes=1))

    assert lines(await jess.cards()) == [("Call the bank", "You asked for 14:30. I was offline until 16:05.")]
    async with jess.database.transaction(user_id=jess.user_id) as session:
        inbox = await read_inbox_beside(session)
    (beside,) = [card.beside for card in inbox.today + inbox.this_week + inbox.no_rush]
    assert isinstance(beside, ReminderBeside)
    assert (beside.due_at, beside.late_until) == (AT_1430, back)


@pytest.mark.parametrize(
    ("room_first", "line"),
    [(True, "Book the room is done."), (False, "You asked for 09:00 at the latest.")],
    ids=["room done first", "friday first"],
)
async def test_a_follow_up_fires_once_on_its_condition_or_its_deadline_whichever_comes_first(
    jess: Jess, *, room_first: bool, line: str
) -> None:
    async with jess.database.transaction(user_id=jess.user_id) as session:
        room = await example_item(session, "Book the room")
        wake = OnCondition(condition=ItemStatusIs(item_id=room.id), deadline=FRIDAY)
        await item(session, "Tell the team", preset=Preset.FOLLOW_UP, space_id=room.space_id, wake=wake)

    async def room_done() -> None:
        async with jess.database.transaction(user_id=jess.user_id) as session:
            await run(session, Complete(item_id=room.id))

    await jess.runs_at(MONDAY)
    if room_first:
        await room_done()
    # Checked on Monday, then on Friday at the deadline, and after: each pass runs the jobs the one before queued
    for at in (MONDAY + timedelta(hours=3), FRIDAY, FRIDAY + timedelta(hours=1)):
        await jess.runs_at(at)
        await jess.runs_at(at + timedelta(seconds=1))
    if not room_first:
        await room_done()
        await jess.runs_at(FRIDAY + timedelta(hours=2))
        await jess.runs_at(FRIDAY + timedelta(hours=3))

    assert lines(await jess.cards()) == [("Tell the team", line)]


async def test_a_conditions_state_is_kept_across_restarts_and_an_unchanged_state_never_fires(jess: Jess) -> None:
    async with jess.database.transaction(user_id=jess.user_id) as session:
        room = await example_item(session, "Book the room")
        any_change = OnCondition(condition=ItemStatusIs(item_id=room.id, status=None), deadline=FRIDAY)
        await run(session, AddReminder(item_id=(await example_item(session, "Tell the team")).id, when=any_change))

    for minutes in (1, 2, 3):  # each worker run a new worker, as after a restart
        await jess.runs_at(MONDAY + timedelta(minutes=minutes))
    async with jess.database.transaction(user_id=jess.user_id) as session:
        states = list((await session.execute(select(ConditionState.state))).scalars())
    assert (states, await jess.cards()) == (["not_started"], [])

    async with jess.database.transaction(user_id=jess.user_id) as session:
        await run(session, ChangeItem(item_id=room.id, status=Status.IN_PROGRESS))
    await jess.runs_at(MONDAY + timedelta(minutes=4))
    await jess.runs_at(MONDAY + timedelta(minutes=4, seconds=1))

    assert lines(await jess.cards()) == [("Tell the team", "Book the room is now in progress.")]


async def _occurrences(session: AsyncSession, item_id: UUID) -> dict[date, str]:
    query = (
        select(Occurrence.scheduled_on, Occurrence.status)
        .join(Series, Series.id == Occurrence.series_id)
        .where(Series.item_id == item_id)
        .order_by(Occurrence.scheduled_on)
        .execution_options(populate_existing=True)
    )
    return {day: status for day, status in (await session.execute(query)).all() if day <= date(2090, 1, 20)}


async def test_done_on_a_repeating_tasks_card_finishes_that_occurrence_only_and_the_next_one_is_reminded(
    jess: Jess,
) -> None:
    async with jess.database.transaction(user_id=jess.user_id) as session:
        plants = (await example_item(session, "Water the plants")).id
        weekly = OnSchedule(rule="FREQ=WEEKLY;BYDAY=FR", starts_on=date(2090, 1, 6), times=[time(18)])
        await run(session, SetRepeat(item_id=plants, repeat=weekly))
        await run(session, AddReminder(item_id=plants, when=BeforeDue(days_before=1, at=time(9))))

    await jess.runs_at(datetime(2090, 1, 5, 8, tzinfo=UTC))  # Thu 05/01 09:00 in Paris
    (card,) = await jess.cards()
    async with jess.database.transaction(user_id=jess.user_id) as session:
        answer = AnswerDecision(decision_id=card.id, version=card.version, answer=ChooseAnswer(option="done"))
        await run(session, answer)
        found = await _occurrences(session, plants)
        status = (await session.execute(select(Item.status).where(Item.id == plants))).scalar_one()

    assert (found, status) == (
        {date(2090, 1, 6): "done", date(2090, 1, 13): "open", date(2090, 1, 20): "open"},
        Status.NOT_STARTED,
    )
    await jess.runs_at(datetime(2090, 1, 12, 8, tzinfo=UTC))  # Thu 12/01, the day before the next one
    assert len(await jess.cards()) == 2


async def test_pausing_jess_on_an_item_holds_its_reminder_until_it_is_back(jess: Jess) -> None:
    async with jess.database.transaction(user_id=jess.user_id) as session:
        bank = (await example_item(session, "Call the bank")).id
        await run(session, AddReminder(item_id=bank, when=At(at=AT_1430)))
        await run(session, ChangeItem(item_id=bank, jess_paused=True))

    await jess.runs_at(AT_1430 + timedelta(hours=1))
    assert await jess.cards() == []
    async with jess.database.transaction(user_id=jess.user_id) as session:
        await run(session, ChangeItem(item_id=bank, jess_paused=False))
    await jess.runs_at(AT_1430 + timedelta(hours=2))

    # Held, then it arrives. (Its line may say late here: the wake is placed by the database clock, years earlier)
    (card,) = lines(await jess.cards())
    assert card[1].startswith("You asked for 14:30.")


async def test_in_an_hour_sets_the_reminder_again(jess: Jess) -> None:
    await remind(jess, "Call the bank", At(at=AT_1430))
    await jess.runs_at(AT_1430)
    (card,) = await jess.cards()
    async with jess.database.transaction(user_id=jess.user_id) as session:
        later = AnswerDecision(decision_id=card.id, version=card.version, answer=ChooseAnswer(option="in_an_hour"))
        answered = await run(session, later)
    assert answered.summary == "I'll remind you at 15:30"

    await jess.runs_at(AT_1430 + timedelta(hours=1))
    assert [(card.state, card.payload["line"]) for card in await jess.cards()] == [
        ("answered", "You asked for 14:30."),
        ("open", "You asked for 15:30."),
    ]


async def test_a_snoozed_condition_reminder_that_fired_late_is_not_said_late_again(jess: Jess) -> None:
    async with jess.database.transaction(user_id=jess.user_id) as session:
        room = await example_item(session, "Book the room")
        when = OnCondition(condition=ItemStatusIs(item_id=room.id), deadline=FRIDAY)
        await run(session, AddReminder(item_id=(await example_item(session, "Tell the team")).id, when=when))
    back = FRIDAY + timedelta(hours=1)  # the worker was stopped past the deadline
    await jess.runs_at(back)
    await jess.runs_at(back + timedelta(seconds=1))
    (card,) = await jess.cards()
    async with jess.database.transaction(user_id=jess.user_id) as session:
        later = AnswerDecision(decision_id=card.id, version=card.version, answer=ChooseAnswer(option="in_an_hour"))
        await run(session, later)

    await jess.runs_at(back + timedelta(hours=1, seconds=1))
    assert [card.payload["line"] for card in await jess.cards()] == [
        "You asked for 09:00 at the latest. I was offline until 10:00.",
        "You asked for 11:00.",
    ]


async def test_a_reminder_is_added_and_said_back_through_the_api(api: AsyncClient, now: Clock) -> None:
    await api.patch("/api/settings", json={"home_time_zone": "Europe/Paris"}, headers=write_headers())
    space = (await api.post("/api/spaces", json={"name": "Home"}, headers=write_headers())).json()["value"]
    created = await api.post(
        "/api/items", json={"title": "Call the bank", "space_id": space["id"]}, headers=write_headers()
    )
    item_id = created.json()["value"]["id"]

    added = await api.post(
        f"/api/items/{item_id}/reminders",
        json={"when": {"kind": "at", "at": "2090-01-05T13:30:00Z"}},
        headers=write_headers(),
    )
    past = await api.post(
        f"/api/items/{item_id}/reminders",
        json={"when": {"kind": "at", "at": now.at.isoformat()}},
        headers=write_headers(),
    )

    assert added.json()["summary"] == "I'll remind you Thu 05/01 at 14:30."
    assert (past.status_code, past.json()["error"]) == (409, "in_the_past")
    listed = (await api.get(f"/api/items/{item_id}/reminders")).json()
    assert [reminder["next_at"] for reminder in listed] == ["2090-01-05T13:30:00Z"]
