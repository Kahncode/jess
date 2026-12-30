"""A script that writes an email (tech §1.5; D166): the card a chat gets, and no way around it."""

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest

from jess.db.database import Database
from jess.settings import JessSettings
from tests.code_desk import code_desk
from tests.library_desk import LibraryDesk, library_desk
from tests.mail_replies_desk import ADA, Replies, replies_desk, shown, writes
from tests.script_desk import HOST, allow, answered, keep


@pytest.fixture
async def mail(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Replies]:
    async with replies_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


@pytest.fixture
async def desk(
    settings: JessSettings, mail: Replies, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[LibraryDesk]:
    async with (
        code_desk(settings, mail.effects.work, mail.effects.client, tmp_path, monkeypatch) as code,
        library_desk(code, mail.folder, monkeypatch) as library,
    ):
        yield library


_SENDS = """
wrote = jess.mail_write(email_id=given.text, say="Say yes")
said.append(wrote.state)
for name in ("mail_send", "effects.request", "code_run"):
    try:
        jess.call(name, {})
    except jess.RefusedError as error:
        said.append(error.code)
"""


async def test_an_email_of_a_script_waits_on_the_card_a_chat_gets_and_leaves_once_after_your_yes(
    mail: Replies, desk: LibraryDesk
) -> None:
    # Allowed for the space, which names nobody: the script reads an email, so it still asks
    await mail.effects.allow(action="mail.send", connection=mail.connection)
    await keep(desk, "replies", _SENDS, tools=["mail_write"])
    email_id = await mail.receive()
    async with mail.chat() as held:
        mail.mail.models.answers = [writes("Monday works.")]
        ran = await desk.run(held, "replies", text=str(email_id))
    assert answered(ran) == ["asked", *["not_declared"] * 3]
    assert mail.sends == []

    card = await mail.card()
    assert (shown(card)["To"], card["beside"]["message"]["text"]) == ([f"Ada Example ({ADA})"], "Monday works.")
    assert await mail.yes(card) == "done"
    assert await mail.again() == "done"
    assert len(mail.sends) == 1


async def test_a_script_of_a_run_that_writes_no_email_writes_none_with_a_service_allowed_either(
    mail: Replies, desk: LibraryDesk
) -> None:
    await allow(desk, HOST)
    body = "try:\n    jess.mail_write(to=[given.text], say='Hello')\nexcept jess.RefusedError as error:\n    said.append(error.code)"
    await keep(desk, "writes", body, tools=["mail_write"])
    async with desk.code.run() as held:
        assert answered(await desk.run(held, "writes", text=ADA)) == ["not_granted"]
    assert (mail.sends, await mail.mail.cards("effects.approve")) == ([], [])
