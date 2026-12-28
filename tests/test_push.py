"""Notifications to your devices (tech §3.12): Jess's API and jobs with the real `secrets`, and a fake push service."""

import json
import logging
from collections.abc import AsyncIterator
from datetime import timedelta
from http import HTTPStatus
from pathlib import Path
from uuid import UUID

import httpx2
import pytest
from cryptography.exceptions import InvalidTag
from httpx2 import Response
from structlog.testing import capture_logs

from jess.db.database import Database
from jess.settings import JessSettings
from jess_secrets.crypto import new_key
from jess_secrets.push.key import FORM, new_value
from jess_secrets.vault import Vault
from tests.conftest import write_headers
from tests.push_desk import DENTIST, PushDesk, push_desk, shown


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[PushDesk]:
    async with push_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def test_each_device_added_gets_a_notification_that_it_alone_can_read(desk: PushDesk) -> None:
    async with desk.browser() as phone, desk.browser() as computer:
        first, second = await desk.subscribe(phone), await desk.subscribe(computer)
        assert (await phone.get("/api/push")).json()["on"] is True

        await desk.send(await desk.notify())

        assert shown(first.messages) == shown(second.messages) == [DENTIST.model_dump()]
        sent = next(each for each in desk.push.requests if each.url.path == first.path)
        assert b"Dentist" not in sent.content
        with pytest.raises(InvalidTag):
            second.decrypt(sent.content)
        assert await desk.rows("SELECT id FROM push_messages") == []

        # The same again changes nothing, and the device can take itself off
        assert (await desk.add(phone, first)).json()["change_set_id"] is None
        off = f"/api/push/devices/{(await phone.get('/api/session')).json()['id']}"
        assert (await phone.delete(off, headers=write_headers())).json()["change_set_id"] is not None
        assert (await phone.get("/api/push")).json()["on"] is False
        assert len(await desk.notify()) == 1


@pytest.mark.parametrize("how", ["signed out", "passkey removed", "unused for 90 days"])
async def test_a_device_signed_out_or_removed_gets_nothing_more(desk: PushDesk, how: str) -> None:
    async with desk.browser() as phone, desk.browser() as computer:
        device = await desk.subscribe(phone)
        waiting = await desk.notify()
        (this,) = [each for each in (await computer.get("/api/devices")).json() if not each["current"]]
        if how == "unused for 90 days":
            async with desk.work.transaction() as session:
                connection = await session.connection()
                old = f"UPDATE sessions SET last_used_at = now() - interval '91 days' WHERE id = '{this['id']}'"  # noqa: S608
                await connection.exec_driver_sql(old)
        else:
            path = f"devices/{this['id']}" if how == "signed out" else f"passkeys/{this['passkey_id']}"
            assert (await computer.delete(f"/api/{path}", headers=write_headers())).status_code == 200

        await desk.send(waiting)

        assert (await desk.notify(), device.messages, desk.push.requests) == ([], [], [])
        assert await desk.rows("SELECT id FROM push_messages") == []


async def test_a_device_its_push_service_calls_gone_is_deleted_and_not_tried_again(desk: PushDesk) -> None:
    async with desk.browser() as phone:
        desk.push.forget(await desk.subscribe(phone))
        await desk.send([*await desk.notify(), *await desk.notify()])

        assert len(desk.push.requests) == 1
        assert await desk.rows("SELECT id FROM push_subscriptions") == []
        assert (await desk.notify(), await desk.waits()) == ([], [])


async def test_a_failed_send_waits_longer_each_time_then_is_recorded(desk: PushDesk) -> None:
    async with desk.browser() as phone:
        device = await desk.subscribe(phone)
        (message,) = await desk.notify()
        desk.push.answer = lambda: Response(HTTPStatus.SERVICE_UNAVAILABLE)
        for _ in range(4):
            await desk.send([message])
        assert [round(each / 30) for each in await desk.waits()] == [1, 2, 10, 30]
        assert await desk.failures() == []

        await desk.send([message])
        assert (len(await desk.waits()), len(await desk.failures())) == (4, 1)
        assert await desk.rows("SELECT id FROM push_messages") == []

        # Another try, after which it goes through once
        (second,) = await desk.notify()
        await desk.send([second])
        desk.push.answer = None
        await desk.send([second, second])
        assert [each["id"] for each in device.messages] == [str(second)]


async def test_a_notification_out_of_date_is_not_sent_late(desk: PushDesk) -> None:
    async with desk.browser() as phone:
        await desk.subscribe(phone)
        await desk.send(await desk.notify(lasts=timedelta(seconds=-1)))
        assert (desk.push.requests, len(await desk.failures())) == ([], 1)

        # The next try would come after its time
        desk.push.answer = lambda: Response(HTTPStatus.SERVICE_UNAVAILABLE)
        await desk.send(await desk.notify(lasts=timedelta(seconds=20)))
        assert (len(desk.push.requests), len(await desk.failures()), await desk.waits()) == (1, 2, [])


@pytest.mark.parametrize(
    "address",
    [
        "https://10.0.0.1/device",
        "https://localhost/device",
        "https://secrets/device",
        "https://push.example.org/device",
        "https://web.push.apple.com.example.org/device",
        "https://evil.example/.notify.windows.com",
        "https://a.b.notify.windows.com/device",
        "https://web.push.apple.com@evil.example/device",
        "https://web.push.apple.com:8443/device",
        "http://web.push.apple.com/device",
    ],
)
async def test_an_address_that_is_no_known_push_service_is_refused(desk: PushDesk, address: str) -> None:
    """Security: by the command when a device is added, and by `secrets` whatever `jess` asks."""
    async with desk.browser() as phone:
        device = desk.push.subscribe((await phone.get("/api/push")).json()["key"])
        refused = await desk.add(phone, device, endpoint=address)
        assert (refused.status_code, refused.json()["error"]) == (422, "not_a_push_service")
        assert (await desk.add(phone, device)).status_code == 200

        async with desk.work.transaction() as session:
            connection = await session.connection()
            await connection.exec_driver_sql(f"UPDATE push_subscriptions SET endpoint = '{address}'")  # noqa: S608
        await desk.send(await desk.notify())
        assert (desk.push.requests, len(await desk.failures())) == ([], 1)


async def test_a_redirect_is_not_followed_nor_tried_again(desk: PushDesk) -> None:
    """Security: a push service can't send Jess into the network it runs in."""
    async with desk.browser() as phone:
        await desk.subscribe(phone)
        desk.push.answer = lambda: Response(HTTPStatus.TEMPORARY_REDIRECT, headers={"Location": "https://10.0.0.1/"})
        await desk.send(await desk.notify())
        assert (len(desk.push.requests), len(await desk.failures()), await desk.waits()) == (1, 1, [])


async def test_the_private_key_is_in_no_answer_log_or_row(
    desk: PushDesk, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    """Security: `jess` sees the public half alone, and its logs hold neither a key nor where a device is."""
    caplog.set_level(logging.DEBUG)
    with capture_logs() as events:
        async with desk.browser() as phone:
            device = await desk.subscribe(phone)
            await desk.send(await desk.notify())
            desk.push.answer = lambda: (_ for _ in ()).throw(httpx2.ConnectError("no route"))
            await desk.send(await desk.notify())
            answers = [await phone.get(path) for path in ("/api/push", "/api/secrets", "/api/activity", "/api/devices")]
        held, recorded = await desk.client.held(desk.user), await desk.client.events(0)

    value = desk.vault.push_key(desk.user, new_value)
    assert value.startswith(FORM)
    # The inventory has nothing to ask you again
    assert (held, recorded) == ([], [])
    out = json.dumps(events, default=str) + caplog.text + "".join(capsys.readouterr())
    said = out + "".join(answer.text for answer in answers) + str([each.headers for each in desk.push.requests])
    assert value.removeprefix(FORM) not in said
    for private in (device.path, device.subscription.auth, DENTIST.body):
        assert private not in out
    tables = await desk.rows(
        "SELECT to_jsonb(s)::text FROM push_subscriptions s UNION SELECT args::text FROM procrastinate_jobs"
    )
    assert value.removeprefix(FORM) not in str(tables)
    assert DENTIST.body not in str(tables)


async def test_after_a_restore_devices_added_before_still_get_notifications(desk: PushDesk, tmp_path: Path) -> None:
    async with desk.browser() as phone:
        device = await desk.subscribe(phone)
        copy, key = tmp_path / "restored.db", desk.vault._key  # noqa: SLF001 - the recovery kit's
        desk.vault.write_snapshot(copy)
        desk.start_secrets(Vault.open(copy, key))
        await desk.send(await desk.notify())
        assert shown(device.messages) == [DENTIST.model_dump()]


async def test_a_device_of_a_vault_that_was_lost_subscribes_again_with_the_new_key(
    desk: PushDesk, tmp_path: Path
) -> None:
    async with desk.browser() as phone:
        old = await desk.subscribe(phone)
        desk.start_secrets(Vault.open(tmp_path / "new.db", new_key()))
        assert (await phone.get("/api/push")).json()["on"] is False
        assert (await desk.add(phone, old)).json()["error"] == "push_key_changed"
        await desk.send(await desk.notify())
        assert (desk.push.requests, await desk.rows("SELECT id FROM push_subscriptions")) == ([], [])

        new = await desk.subscribe(phone)
        await desk.send(await desk.notify())
        assert (len(new.messages), old.messages) == (1, [])
