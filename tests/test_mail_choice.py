"""What Jess may do in a mailbox (D141): the sign-in asks for exactly what is on, and the send probe says what it could."""

from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import pytest
from pydantic import SecretStr
from sqlalchemy import make_url, select

from jess.commands.mail.opening import hold_mail, open_mail
from jess.db.connection_models import CalendarRow
from jess.db.database import Database
from jess.providers.problems import PermissionMissingError
from jess.send_probe import probe_mailboxes
from jess.settings import JessSettings
from shared.sign_in_contract import Permission
from tests.conftest import write_headers
from tests.mail_desk import ACCOUNT, NOW, MailDesk, mail_desk

GOOGLE = "https://www.googleapis.com/auth/"


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[MailDesk]:
    async with mail_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def asked(desk: MailDesk) -> dict[str, str]:
    """What the next sign-in asks Google for."""
    address = await desk.jess.address(str(desk.account))
    return {name: value for name, (value,) in parse_qs(urlsplit(address).query).items()}


async def view(desk: MailDesk) -> dict[str, Any]:
    (connection,) = await desk.jess.list()
    return connection


async def test_what_is_turned_on_later_is_asked_for_alone_and_adds_to_the_rest(desk: MailDesk) -> None:
    assert (await view(desk))["missing"] == []
    chosen = await desk.choose(on=True, send=True)
    assert chosen["missing"] == ["mail_send"]

    question = await asked(desk)
    assert (question["scope"].split(), question["include_granted_scopes"]) == (
        ["openid", f"{GOOGLE}gmail.send"],
        "true",
    )
    await desk.sign_in()

    connection = await view(desk)
    assert (connection["missing"], connection["mail"]["choice"]["send"]) == ([], True)
    assert (await desk.test())["can_send"] == "yes"
    # What it had still works
    desk.box.receive("Kick-off", at=NOW)
    await desk.read()
    assert await desk.subjects() == ["Kick-off"]


async def test_what_is_turned_off_stops_at_once_and_the_next_sign_in_asks_without_it(desk: MailDesk) -> None:
    await desk.choose(on=True, send=True)
    await desk.sign_in()
    await desk.choose(on=True)

    question = await asked(desk)
    assert "include_granted_scopes" not in question
    assert f"{GOOGLE}gmail.send" not in question["scope"].split()
    assert {f"{GOOGLE}gmail.readonly", f"{GOOGLE}contacts.readonly"} <= set(question["scope"].split())
    # Named by the self-check until then: its token still could
    (probed,) = await probe_mailboxes(desk.database, desk.jess.secrets)
    assert (probed["chosen"], probed["can_send"]) == (False, "yes")
    await desk.choose(on=False)
    async with desk.session() as session:
        with pytest.raises(PermissionMissingError):
            await open_mail(session, desk.jess.secrets, desk.account)


async def test_a_permission_turned_off_never_comes_back_with_another(desk: MailDesk) -> None:
    await desk.choose(on=True, send=True)
    await desk.sign_in()
    await desk.choose(on=True)
    await desk.sign_in()
    await desk.choose(on=True, organize=True)

    assert "include_granted_scopes" not in await asked(desk)
    await desk.sign_in()

    connection = await view(desk)
    assert (connection["missing"], "mail_send" in connection["granted"]) == ([], False)
    assert (await desk.test())["can_send"] == "no"


async def test_a_sign_in_that_comes_back_with_more_than_is_on_is_not_kept(desk: MailDesk) -> None:
    await desk.choose(on=True, send=True)
    await desk.sign_in()
    # Google remembers what the account allowed, and Jess no longer does
    await desk.jess.remove(str(desk.account))
    desk.account = UUID(await desk.jess.add())
    await desk.choose(on=True)
    await desk.sign_in()
    await desk.choose(on=True, organize=True)

    assert (await desk.sign_in())["sign_in"] == "more_than_on"
    assert (await view(desk))["missing"] == ["mail_organize"]
    assert (await desk.test())["can_send"] == "no"

    await desk.sign_in()
    assert (await view(desk))["missing"] == []
    assert (await desk.test())["can_send"] == "no"


async def test_a_permission_left_out_at_the_sign_in_is_said_and_the_calendars_still_work(desk: MailDesk) -> None:
    await desk.choose(on=False)
    await desk.choose(on=True, organize=True)
    await desk.sign_in(without="gmail.messages.modify")

    tried = await desk.jess.test(str(desk.account))

    assert tried["problem"] is None
    assert tried["connection"]["missing"] == ["mail_organize"]
    problem = tried["mail"]["problem"]
    assert (problem["problem"], problem["permission"]) == ("permission_missing", Permission.MAIL_ORGANIZE)
    assert tried["mail"]["can_send"] == "no"


async def test_the_setup_test_writes_a_draft_and_leaves_none(desk: MailDesk) -> None:
    before = len(desk.jess.google.requests)

    tested = await desk.test()

    assert (tested["problem"], desk.box.drafts, desk.box.sent) == (None, {}, [])
    drafts = [each for each in desk.jess.google.requests[before:] if "/drafts" in each.url.path]
    assert {"POST", "DELETE"} <= {each.method for each in drafts if not each.url.path.endswith("/send")}


@pytest.mark.parametrize("looking", [MailDesk.test, MailDesk.sign_in])
async def test_looking_at_a_mailbox_waits_for_a_read_under_way(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, looking: Callable[[MailDesk], Any]
) -> None:
    async with mail_desk(_impatient(settings), database, user_id, tmp_path) as desk:
        calendars = desk.jess.google.accounts[ACCOUNT].calendars
        for calendar in calendars.all():
            calendars.put(calendar["id"], calendar | {"summary": "Renamed"})

        async with desk.session() as reading:
            assert await hold_mail(reading, desk.account)
            # What the look at the account writes before its mail
            await reading.execute(select(CalendarRow.id).with_for_update())
            # Its answer isn't the one expected, and says what it gave up waiting for: the read, not a row. Writing one
            # first would block a read that hasn't written it yet
            with pytest.raises(AssertionError, match=r"LockNotAvailable.*pg_advisory_xact_lock\(\w+\('mail:'"):
                await looking(desk)

        assert (await desk.test())["problem"] is None


def _impatient(settings: JessSettings) -> JessSettings:
    """The API's database, where it gives up at once instead of waiting for a lock."""
    url = make_url(settings.database.app_url().get_secret_value())
    url = url.update_query_dict({"options": "-c lock_timeout=10ms"})
    database = {"url": SecretStr(url.render_as_string(hide_password=False))}
    return settings.model_copy(update={"database": settings.database.model_copy(update=database)})


async def test_once_mail_was_chosen_its_card_has_nothing_to_ask(desk: MailDesk) -> None:
    await desk.jess.write("/api/onboarding/finish", {"keys": []})
    news = {"news": [{"key": "feature:mail", "title": "Connect your mail too?"}]}

    assert (await desk.jess.write("/api/onboarding/news", news)).json()["value"] == 0


async def test_sending_without_mail_is_refused(desk: MailDesk) -> None:
    path = f"/api/connections/{desk.account}/mail"

    refused = await desk.jess.api.put(path, headers=write_headers(), json={"on": False, "send": True})

    assert refused.status_code == 422
    assert (await view(desk))["mail"]["choice"] == {
        "on": True,
        "send": False,
        "organize": False,
        "auto_reply": False,
    }


async def test_the_self_check_hears_of_each_mailbox_and_nothing_is_ever_sent(desk: MailDesk) -> None:
    (found,) = await probe_mailboxes(desk.database, desk.jess.secrets)

    assert (found["chosen"], found["can_send"]) == (False, "no")
    assert "@" not in str(found["account"])
    assert desk.box.sent == []
