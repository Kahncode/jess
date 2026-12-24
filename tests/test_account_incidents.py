"""An account that stops working, is signed in to again, or is removed (tech §5.1): nothing is lost, one card says it."""

from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.accounts.new_home import move_in
from jess.commands.calendars.writes import new_event_id
from jess.commands.runs.registry import ROUTINES, Need, Outcome, Routine
from jess.db.calendar_models import CalendarEventRow
from jess.db.database import Database
from jess.db.models import PlannedBlock
from jess.settings import JessSettings
from jess.worker.main import run_worker
from shared.sign_in_contract import REDIRECT_PATH
from tests.calendar_copy import NOW
from tests.calendar_desk import Desk, calendar_desk, content
from tests.connected_jess import VALUE_HEADERS, ConnectedJess
from tests.fake_calendar import ME, event
from tests.fake_google import CLIENT


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Desk]:
    async with calendar_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def add_account(jess: ConnectedJess, account: str) -> str:
    connection_id = await jess.add()
    assert await jess.sign_in(connection_id, account) == {"connected": connection_id}
    return connection_id


async def test_an_ended_sign_in_raises_one_card_and_a_new_one_loses_nothing(desk: Desk) -> None:
    jess, copy, account = desk.copy.jess, desk.copy, str(desk.copy.account)
    calendar = (await desk.set_up())["calendar_id"]
    event_id = new_event_id()
    await desk.write((event_id, content("Outline")))
    desk.google.events.put(ME, event("Dentist", "2027-01-04", "2027-01-05"), event("Old", "2027-01-05", "2027-01-06"))
    await copy.sync()
    events, blocks = await desk.rows(CalendarEventRow), await desk.rows(PlannedBlock)

    # No answer from Google isn't a broken sign-in
    jess.google.calendars = "unavailable"
    await copy.sync(NOW + timedelta(minutes=2))
    assert ((await jess.list())[0]["health"], await jess.cards()) == ("working", [])
    jess.google.calendars = None
    jess.google.end_sign_in("1001")
    for minutes in (20, 60, 120):
        await copy.sync(NOW + timedelta(minutes=minutes))
        await jess.test(account)

    (card,) = await jess.cards()
    beside, (connection,) = card["beside"], await jess.list()
    assert (card["kind"], beside["connection_id"], beside["problem"]) == ("connections.ended", account, "sign_in_ended")
    assert beside["since"] == connection["broken_since"] == card["decide_by"]
    # Only its working again closes it
    answer = {"version": card["version"], "answer": {"template": "choose", "option": "open"}}
    refused = await jess.write(f"/api/decisions/{card['id']}/answer", answer)
    assert refused.json()["error"] == "standing_decision"
    assert [each.id for each in await desk.rows(CalendarEventRow)] == [each.id for each in events]

    desk.google.events.put(ME, event("Dentist", "2027-01-07", "2027-01-08"), event("New", "2027-01-09", "2027-01-10"))
    desk.google.events.delete(ME, "Old")
    assert await jess.sign_in(account, "1001") == {"reconnected": account}
    done = await jess.catch_up(account)

    assert (done["problem"], done["changed"], done["unread"], done["waits_for"]) == (None, 3, [], [])
    assert (done["jess_calendar"]["state"], done["jess_calendar"]["calendar_id"]) == ("ready", calendar)
    assert desk.account.made_by_app == {calendar}
    assert (await jess.cards(), desk.says(calendar)) == ([], {event_id: "Outline"})
    linked = [(each.id, each.google_event_id) for each in await desk.rows(PlannedBlock)]
    assert linked == [(each.id, each.google_event_id) for each in blocks]

    # Another incident is another card
    jess.google.end_sign_in("1001")
    await jess.test(account)
    assert [each["id"] == card["id"] for each in await jess.cards()] == [False]


async def test_a_sign_in_that_ends_soon_and_then_ends_has_one_card(desk: Desk, settings: JessSettings) -> None:
    jess, account = desk.copy.jess, str(desk.copy.account)
    jess.google.lasts = int(timedelta(days=5).total_seconds())
    await jess.sign_in(account, "1001")
    await run_worker(settings, wait=False, install_signal_handlers=False)
    (soon,) = [card for card in await jess.cards() if card["kind"] != "connections.ended"]
    assert (soon["kind"], soon["beside"]["connection_id"]) == ("secrets.expiring", account)

    jess.google.end_sign_in("1001")
    await jess.test(account)
    assert [card["kind"] for card in await jess.cards()] == ["connections.ended"]

    jess.google.lasts = None
    await jess.sign_in(account, "1001")
    assert await jess.cards() == []


async def test_removing_an_account_leaves_no_secret_of_it_in_the_vault(desk: Desk) -> None:
    jess, account = desk.copy.jess, str(desk.copy.account)
    other = await add_account(jess, "1002")
    await desk.copy.sync()
    # Under way when it is removed: a sign-in at Google, and a field for its app's codes
    brought = jess.google.consent(await jess.address(account), "1001")
    field = (await jess.write(f"/api/connections/{account}/client/fields")).json()["path"]

    assert await jess.remove(account) == {"held_jess_calendar": False, "asks_where": False}

    late = await jess.returning.get(REDIRECT_PATH, params=brought)
    assert "sign_in=state_refused" in late.headers["location"]
    assert (await jess.api.post(field, headers=VALUE_HEADERS, content=CLIENT.encode())).status_code >= 400
    (left,) = await jess.list()
    kept = {secret["id"] for secret in left["secrets"]}
    assert (left["id"], len(kept)) == (other, 2)
    assert {str(each.id) for each in await jess.secrets.held(desk.copy.user)} == kept
    assert {secret["id"] for secret in (await jess.api.get("/api/secrets")).json()} == kept
    assert await desk.rows(CalendarEventRow) == []
    assert (await jess.test(other))["problem"] is None


async def test_an_account_removed_then_connected_again_has_its_events_and_links_back(desk: Desk) -> None:
    jess, copy = desk.copy.jess, desk.copy
    calendar = (await desk.set_up())["calendar_id"]
    event_id = new_event_id()
    await desk.write((event_id, content("Outline")))
    desk.google.events.put(ME, event("Dentist", "2027-01-04", "2027-01-05"))
    await copy.sync()
    before = await copy.period()

    assert await jess.remove(str(copy.account)) == {"held_jess_calendar": True, "asks_where": False}
    gone = await copy.period()
    # The event of a planned time isn't shown beside it, so its link is what keeps it from showing twice
    assert (gone["events"], [each["id"] for each in gone["blocks"]]) == ([], [each["id"] for each in before["blocks"]])

    copy.account = UUID(await add_account(jess, "1001"))
    found = await desk.set_up()
    await copy.sync()

    assert (found["state"], found["calendar_id"], desk.account.made_by_app) == ("ready", calendar, {calendar})
    assert await copy.titles() == [each["title"] for each in before["events"]] == ["Dentist"]
    assert [each.google_event_id for each in await desk.rows(PlannedBlock)] == [event_id]
    assert event_id in [each.external_id for each in await desk.rows(CalendarEventRow)]


@pytest.mark.parametrize("answer", ["another", "wait"])
async def test_when_the_jess_calendars_account_goes_you_say_where_a_new_one_is_made(desk: Desk, answer: str) -> None:
    jess, copy = desk.copy.jess, desk.copy
    old = (await desk.set_up())["calendar_id"]
    other = await add_account(jess, "1002")
    removed = await jess.remove(str(copy.account))
    (card,) = await jess.cards()
    assert (removed["asks_where"], card["kind"]) == (True, "calendars.new_home")
    assert [option["key"] for option in card["payload"]["options"]] == [other, "wait"]
    # Nothing is made before you say so
    assert jess.google.accounts["1002"].made_by_app == set()

    option = other if answer == "another" else "wait"
    body = {"version": card["version"], "answer": {"template": "choose", "option": option}}
    assert (await jess.write(f"/api/decisions/{card['id']}/answer", body)).status_code == 200
    if answer == "another":
        # What the queued job does
        async with copy.database.transaction(user_id=copy.user) as session:
            await move_in(session, jess.secrets, UUID(other))
    copy.account = UUID(await add_account(jess, "1001"))

    state = (await desk.set_up())["state"]
    assert (state, await jess.cards()) == ("elsewhere" if answer == "another" else "ready", [])
    assert desk.account.made_by_app == {old}
    assert len(jess.google.accounts["1002"].made_by_app) == (1 if answer == "another" else 0)


async def test_a_move_that_failed_is_asked_until_the_jess_calendar_has_a_home(desk: Desk) -> None:
    jess, copy = desk.copy.jess, desk.copy
    await desk.set_up()
    other = await add_account(jess, "1002")
    jess.google.end_sign_in("1002")
    await jess.remove(str(copy.account))

    async def choose_other() -> None:
        (card,) = [each for each in await jess.cards() if each["kind"] == "calendars.new_home"]
        body = {"version": card["version"], "answer": {"template": "choose", "option": other}}
        assert (await jess.write(f"/api/decisions/{card['id']}/answer", body)).status_code == 200
        async with copy.database.transaction(user_id=copy.user) as session:
            await move_in(session, jess.secrets, UUID(other))

    await choose_other()
    assert await jess.sign_in(other, "1002") == {"reconnected": other}
    assert jess.google.accounts["1002"].made_by_app == set()
    # Still asked, and the same answer now works
    await choose_other()

    (made,) = jess.google.accounts["1002"].made_by_app
    done = (await jess.catch_up(other))["jess_calendar"]
    assert (done["state"], done["calendar_id"], await jess.cards()) == ("ready", made, [])


async def test_a_routine_that_failed_for_an_account_names_it(
    desk: Desk, settings: JessSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    jess, account = desk.copy.jess, str(desk.copy.account)

    async def fails(session: Any) -> Outcome:  # noqa: ANN401
        raise RuntimeError(session)

    async def present(session: Any) -> bool:  # noqa: ANN401, ARG001
        return True

    needs = (Need(what="your calendars", present=present, connection=f"google:{account}"),)
    name = "tests.accounts.reads"
    routine = Routine(name=name, label="the reading", script=fails, next_time=lambda at: at, needs=needs)
    monkeypatch.setitem(ROUTINES, name, routine)

    async def its_account() -> dict[str, Any] | None:
        listed = (await jess.api.get("/api/automations")).json()
        return next(each["account"] for each in listed if each["routine"] == name)

    assert (await jess.write(f"/api/automations/routines/{name}/run-now")).status_code == 200
    await run_worker(settings, wait=False, install_signal_handlers=False)
    # It failed for a reason of its own
    assert await its_account() is None
    jess.google.end_sign_in("1001")
    await jess.test(account)

    assert await its_account() == {"id": account, "name": "Google, personal account", "problem": "sign_in_ended"}
