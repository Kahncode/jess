"""The send list (features §13): what only you can send, once each, in the wrap or at a time of its own."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.briefing.examples import example_message
from jess.commands.routines.kinds import NoSettings, part_kind
from jess.commands.routines.shipped import ship
from jess.commands.series import clock
from jess.db.database import Database
from jess.settings import JessSettings
from tests.conftest import write_headers
from tests.mail_replies_desk import Replies, replies_desk

FRIDAYS = {"kind": "at_time", "at": "17:00:00", "days": [4]}


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Replies]:
    """An account Jess drafts in, and doesn't send from."""
    async with replies_desk(settings, database, user_id, tmp_path, monkeypatch, send=False) as desk:
        yield desk


async def write(desk: Replies, method: str, path: str, body: Any = None, status: int = 200) -> Any:  # noqa: ANN401
    done = await desk.mail.jess.api.request(method, f"/api{path}", headers=write_headers(), json=body)
    assert done.status_code == status, done.text
    return done.json()


async def listed(desk: Replies) -> list[str]:
    answer = (await desk.mail.jess.api.get("/api/send-list")).json()
    return [each["link"]["id"] for each in answer["messages"]]


async def routines(desk: Replies) -> dict[str, dict[str, Any]]:
    return {each["shipped"]: each for each in (await desk.mail.jess.api.get("/api/routines")).json()}


async def drafted(desk: Replies) -> dict[str, Any]:
    async with desk.chat() as held:
        await desk.write(held, "Monday works.", email_id=str(await desk.receive()))
    return await desk.card("mail.draft")


async def message(desk: Replies) -> str:
    async with desk.mail.session() as session:
        return str(await example_message(session))


@pytest.mark.parametrize("how", ["opened", "skipped"])
async def test_a_message_opened_or_skipped_is_never_shown_again(desk: Replies, how: str) -> None:
    draft = await drafted(desk)
    first, other = await message(desk), await message(desk)
    assert await listed(desk) == [draft["id"], first, other]

    for each in (draft["id"], first):
        await write(desk, "POST", f"/send-list/{each}/leave", {"how": how})
        assert each not in await listed(desk)
        # Nor twice, from another device
        await write(desk, "POST", f"/send-list/{each}/leave", {"how": how}, status=404)
    assert await listed(desk) == [other]
    # The draft's card still says what became of it, and nothing was sent by Jess
    assert [each["id"] for each in await desk.mail.cards("mail.draft")] == [draft["id"]]
    assert {each["id"] for each in await desk.mail.cards("messages.hand_off")} == {other}
    assert desk.sent == []


async def test_with_mail_turned_off_only_the_other_messages_are_left(desk: Replies) -> None:
    await drafted(desk)
    other = await message(desk)
    await desk.mail.choose(on=False)

    assert await listed(desk) == [other]
    async with desk.mail.session() as session:
        assert not await part_kind("brief.answers").rows(session, NoSettings(), clock.now())


async def test_with_a_time_it_is_a_check_in_of_its_own_and_back_in_the_wrap_without(desk: Replies) -> None:
    def in_wrap(now: dict[str, dict[str, Any]]) -> bool:
        return next(each["is_on"] for each in now["wrap"]["parts"] if each["part"]["kind"] == "wrap.send_list")

    async with desk.mail.session() as session:
        await ship(session)

    await write(desk, "PUT", "/send-list/time", {"at": FRIDAYS})
    now = await routines(desk)
    assert (now["send_list"]["is_on"], now["send_list"]["schedule"]["days"], in_wrap(now)) == (True, [4], False)
    await write(desk, "PUT", "/send-list/time", {"at": FRIDAYS | {"days": [3]}})
    assert (await routines(desk))["send_list"]["schedule"]["days"] == [3]

    undone = await write(desk, "PUT", "/send-list/time", {"at": None})
    now = await routines(desk)
    assert ("send_list" in now, in_wrap(now)) == (False, True)
    await write(desk, "POST", f"/activity/{undone['change_set_id']}/undo")
    now = await routines(desk)
    assert (now["send_list"]["is_on"], in_wrap(now)) == (True, False)
