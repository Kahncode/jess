"""The setup of a Google account (tech §5.6): what each part of its test finds, and what may still change before it."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands import Actor, execute
from jess.commands.calendars.views import count_ahead
from jess.commands.spaces import CreateSpace
from jess.db.database import Database
from jess.settings import JessSettings
from tests.calendar_copy import NOW, Copy
from tests.conftest import write_headers
from tests.connected_jess import ConnectedJess, connected_jess
from tests.fake_calendar import ME, event
from tests.fake_google import PROJECT
from tests.fake_google.google import CLIENT_ID


@pytest.fixture
async def jess(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path
) -> AsyncIterator[ConnectedJess]:
    async with connected_jess(settings, database, user_id, tmp_path) as jess:
        yield jess


async def test_contacts_are_tested_apart_and_the_calendars_work_without_them(jess: ConnectedJess) -> None:
    connection_id = await jess.add()
    assert (await jess.test(connection_id))["contacts"]["problem"] == "not_signed_in"
    await jess.sign_in(connection_id, "1001")
    assert (await jess.test(connection_id))["contacts"] is None

    jess.google.switched_off = {"people"}
    off = await jess.test(connection_id)
    assert (off["problem"], off["connection"]["health"]) == (None, "working")
    assert off["contacts"] == {
        "problem": "api_switched_off",
        "permission": None,
        "api": "contacts",
        "project": PROJECT,
    }

    jess.google.switched_off = set()
    # Google forgets what you allowed before, which it would add back
    jess.google.end_sign_in("1001")
    await jess.sign_in(connection_id, "1001", without="contacts.readonly")
    # A box left unticked: the setup goes on with the next sign-in
    assert await jess.sign_in(connection_id, "1001", without="contacts.readonly") == {"connected": connection_id}
    unticked = await jess.test(connection_id)
    assert (unticked["problem"], unticked["contacts"]["permission"]) == (None, "contacts_read")


async def change(jess: ConnectedJess, connection_id: str, kind: str, space: UUID) -> tuple[int, dict[str, Any]]:
    body = {"kind": kind, "space_id": str(space)}
    answer = await jess.api.patch(f"/api/connections/{connection_id}", headers=write_headers(), json=body)
    return answer.status_code, answer.json()


async def test_the_kind_and_the_space_change_until_the_first_sign_in(
    jess: ConnectedJess, database: Database, user_id: UUID
) -> None:
    connection_id = await jess.add()
    async with database.transaction(user_id=user_id) as session:
        work = (await execute(session, CreateSpace(name="Work"), actor=Actor.YOU)).value.id
    await jess.address(connection_id)
    (started,) = await jess.list()
    # Before Google said anything: links open the right project
    assert (started["client_id"], started["project"], started["problem"]) == (CLIENT_ID, PROJECT, "not_signed_in")

    _, moved = await change(jess, connection_id, "personal", work)
    assert (moved["value"]["space_id"], moved["value"]["client_id"]) == (str(work), CLIENT_ID)
    # An app made for one kind doesn't let the other in: its codes are forgotten
    _, other = await change(jess, connection_id, "work", work)
    view = other["value"]
    assert (view["kind"], view["name"], view["client_id"], view["secrets"]) == (
        "work",
        "Google, work account",
        None,
        [],
    )

    await jess.give_client(connection_id)
    await jess.sign_in(connection_id, "1001")
    status, refused = await change(jess, connection_id, "personal", jess.space)
    assert (status, refused["error"]) == (409, "signed_in_already")


async def test_the_jess_calendar_is_told_apart_and_the_events_ahead_are_counted_once_read(
    jess: ConnectedJess, database: Database, user_id: UUID
) -> None:
    copy = await Copy.connect(jess, database, user_id)
    await jess.write(f"/api/connections/{copy.account}/jess-calendar")
    (connection,) = await jess.list()
    assert [each["name"] for each in connection["calendars"] if each["jess"]] == ["Jess"]

    async def ahead() -> int | None:
        async with database.transaction(user_id=user_id) as session:
            (account,) = await count_ahead(session, NOW)
        assert account.connection_id == copy.account
        return account.events

    assert await ahead() is None
    jess.google.events.put(
        ME,
        event("Past", "2026-12-20T09:00:00Z", "2026-12-20T10:00:00Z"),
        event("Soon", "2027-01-04T09:00:00Z", "2027-01-04T10:00:00Z"),
        event("Whole day", "2027-02-04", "2027-02-05"),
    )
    await copy.sync()
    assert await ahead() == 2
    assert (await jess.api.get("/api/calendar/ahead")).status_code == 200
