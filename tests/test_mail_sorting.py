"""Sorting new mail (features §14, D144): each email once, what it calls for, and what your corrections teach."""

from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands.mail_sorting import sorting_run
from jess.commands.mail_sorting.routine import ROUTINE
from jess.commands.runs.policy import sources_digest
from jess.db.database import Database
from jess.settings import JessSettings
from tests.conftest import write_headers
from tests.mail_sorting_desk import ADA, SortingMail, read, sorting_mail, to_do
from tests.outside_desk import read_by_models, unmarked_in

NEEDED = {"needs_user": True, "calls_for": ["reply"]}


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[SortingMail]:
    async with sorting_mail(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


async def test_new_mail_is_sorted_once_and_nothing_new_asks_no_model(desk: SortingMail) -> None:
    await desk.receive("Spring sale", "Everything must go", at=desk.now - timedelta(hours=3))
    await desk.receive("The forms", "Can you sign the blue forms?", at=desk.now - timedelta(hours=2))
    await desk.receive("Fine by me", at=desk.now, labels=("SENT",))

    await desk.wake(read({}, NEEDED | to_do("Sign the forms")))

    listed = [(each["subject"], each["needs_you"], each["calls_for"]) for each in await desk.sorted()]
    assert listed == [("The forms", True, ["task"]), ("Spring sale", False, [])]
    # Someone else's words are marked, and none of an email's text is kept
    assert "blue forms" in read_by_models(desk.models.calls)
    assert "blue forms" not in unmarked_in(desk.models.calls)
    kept = await desk.run(
        "SELECT sorted_emails::text || coalesce(captures::text, '') FROM sorted_emails"
        " LEFT JOIN captures ON captures.id = capture_id"
    )
    assert "blue forms" not in "".join(kept.scalars())

    before = desk.asked()
    await desk.wake()
    async with desk.session() as session:
        first, again = await sources_digest(session, ROUTINE), await sources_digest(session, ROUTINE)
    # Its source says that nothing changed, so the next time is skipped
    assert first == again is not None
    assert desk.asked() == before


async def test_a_run_cut_short_leaves_each_email_sorted_or_to_sort(
    desk: SortingMail, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sorting_run, "_AT_ONCE", 1)
    for number in range(3):
        await desk.receive(f"Letter {number}", at=desk.now - timedelta(hours=5 - number))

    # The model is gone after the first, as at a spending limit: the rest waits for the next time
    await desk.wake(read(to_do("Do the first")), 503)
    assert [each["subject"] for each in await desk.sorted()] == ["Letter 0"]
    calls = len(desk.models.calls)
    await desk.wake(read({}), read({}))

    assert [each["subject"] for each in await desk.sorted()] == ["Letter 2", "Letter 1", "Letter 0"]
    assert "Letter 0" not in read_by_models(desk.models.calls[calls:])
    assert (await desk.run("SELECT count(*) FROM capture_things")).scalar_one() == 1


async def test_a_spending_limit_stops_it_and_what_waited_is_sorted_later(desk: SortingMail) -> None:
    await desk.receive("The forms")
    limit = {"target": {"routine": "mail.sort"}, "amount": "0"}
    done = await desk.jess.api.put("/api/costs/limits", headers=write_headers(), json=limit)
    assert done.is_success, done.text

    await desk.wake()
    assert (await desk.sorted(), desk.asked()) == ([], 0)

    done = await desk.jess.api.put("/api/costs/limits", headers=write_headers(), json=limit | {"amount": "5"})
    assert done.is_success, done.text
    await desk.wake(read(NEEDED))
    assert [each["needs_you"] for each in await desk.sorted()] == [True]


async def test_a_correction_is_given_for_the_senders_next_email_and_can_be_undone(desk: SortingMail) -> None:
    await desk.receive("Weekly figures", at=desk.now - timedelta(hours=4))
    await desk.receive("Lunch", sender="Tom <tom@example.net>", at=desk.now - timedelta(hours=3))
    await desk.wake(read(NEEDED, {}))
    corrected = await desk.correct("Weekly figures", matters=False)
    await desk.correct("Lunch", matters=True)
    assert {each["subject"]: each["needs_you"] for each in await desk.sorted()} == {
        "Weekly figures": False,
        "Lunch": True,
    }

    start = len(desk.models.calls)
    await desk.receive("Something else", sender=ADA)
    await desk.wake(read({}))
    told = read_by_models(desk.models.calls[start:])
    assert "ada@example.com): Weekly figures" in told
    assert "doesn't matter" in told
    # Tom's is nothing like it
    assert "Lunch" not in told
    assert "Weekly figures" not in unmarked_in(desk.models.calls[start:])

    assert (await desk.jess.write(f"/api/activity/{corrected}/undo")).is_success
    start = len(desk.models.calls)
    await desk.receive("And again", sender=ADA)
    await desk.wake(read({}))
    assert "Weekly figures" not in read_by_models(desk.models.calls[start:])


async def test_an_answer_that_never_holds_costs_its_email_alone(desk: SortingMail) -> None:
    await desk.receive("Broken", at=desk.now - timedelta(hours=4))
    await desk.receive("Fine", at=desk.now - timedelta(hours=3))
    wrong = {"needs_user": True, "calls_for": ["task"]}

    # Twice about both, twice about the first alone, then the second alone
    await desk.wake(*(read(wrong, {}) for _ in range(2)), *(read(wrong) for _ in range(2)), read(NEEDED))

    assert [(each["subject"], each["outcome"]) for each in await desk.sorted()] == [
        ("Fine", "sorted"),
        ("Broken", "unreadable"),
    ]
