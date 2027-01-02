"""New mail (tech §5.1): found once, never Spam nor the trash, and nothing of its text kept (features §19)."""

import logging
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import OperationalError
from structlog.testing import capture_logs

from jess.commands.layer import Actor, execute
from jess.commands.mail import polling
from jess.commands.mail.choosing import ChooseMail
from jess.commands.mail.finding import keep
from jess.commands.mail.markers import mail_marker
from jess.commands.mail.opening import open_mail
from jess.commands.mail.polling import queue_due_mail
from jess.commands.series import clock
from jess.db.database import Database
from jess.db.mail_models import EmailRow, Mailbox
from jess.settings import JessSettings
from jess.worker.main import run_worker
from shared.mail_contract import MailLabel
from shared.sign_in_contract import MailChoice
from tests.conftest import ScratchDatabase
from tests.mail_desk import ACCOUNT, NOW, SECRETS_OF_AN_EMAIL, MailDesk, ago, mail_desk

MINUTE = timedelta(minutes=2)


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[MailDesk]:
    async with mail_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def test_each_email_is_found_once_whatever_happened_since_the_last_read(desk: MailDesk) -> None:
    box = desk.box
    box.receive("Too old", at=ago(days=15))
    for number in range(3):
        box.receive(f"Before {number}", at=ago(days=1, minutes=-number))
    await desk.read()
    assert await desk.subjects() == ["Before 0", "Before 1", "Before 2"]

    # Jess is down for a day, then for so long that Google forgot where it was
    box.receive("While down", at=NOW)
    box.receive("Answer", at=NOW + MINUTE, labels=("SENT",))
    box.put_draft(None, {"Subject": "A draft"}, "Not an email yet")
    await desk.read(NOW + timedelta(days=1))
    await desk.read(NOW + timedelta(days=1) + MINUTE)
    box.receive("While away", at=NOW + timedelta(days=9))
    box.forget_history()
    await desk.read(NOW + timedelta(days=30))
    await desk.read(NOW + timedelta(days=30) + MINUTE)

    assert await desk.subjects() == ["Before 0", "Before 1", "Before 2", "While down", "Answer", "While away"]
    # Its headers were asked for once too
    assert len(box.given) == len(set(box.given)) == 6


async def test_an_empty_mailbox_is_read_like_any_other(desk: MailDesk) -> None:
    await desk.read()
    box = await desk.mailbox()
    assert box is not None
    assert (box.problem, box.failures) == (None, 0)

    desk.box.receive("The first one", at=NOW)
    await desk.read(NOW + MINUTE)
    assert await desk.subjects() == ["The first one"]


async def test_a_read_cut_short_is_taken_up_where_it_was(desk: MailDesk) -> None:
    await desk.read()
    for number in range(20):
        desk.box.receive(f"{number:02}", at=NOW + timedelta(seconds=number))
    read = desk.jess.google.accounts[ACCOUNT].mail.messages
    lost = {name: read.pop(name) for name in list(read)[-1:]}
    # Google gives something unreadable for the last one
    read |= {name: {"id": name, "snippet": "", "payload": {"headers": []}} for name in lost}
    await desk.read(NOW + MINUTE)
    box = await desk.mailbox()
    assert box is not None
    assert (box.problem, box.failures, len(await desk.subjects())) == ("unreachable", 1, 19)
    assert box.next_read_at > NOW + 2 * MINUTE

    read |= lost
    await desk.read(NOW + 3 * MINUTE)

    assert await desk.subjects() == [f"{number:02}" for number in range(20)]
    box = await desk.mailbox()
    assert box is not None
    assert (box.problem, box.failures) == (None, 0)


async def test_an_address_header_no_one_can_read_stops_nothing(desk: MailDesk) -> None:
    desk.box.receive("Nested", sender="a@example.com " + "(" * 5000 + ")" * 5000, at=ago(hours=2))
    desk.box.receive("Beside it", at=ago(hours=1))

    await desk.read()

    async with desk.session() as session:
        found = (await session.execute(select(EmailRow.subject, EmailRow.sender).order_by(EmailRow.at))).all()
    assert [(subject, sender is None) for subject, sender in found] == [("Nested", True), ("Beside it", False)]


async def test_turning_mail_off_waits_for_a_read_under_way(desk: MailDesk, monkeypatch: pytest.MonkeyPatch) -> None:
    off = ChooseMail(connection_id=desk.account, choice=MailChoice())

    async def turned_off_meanwhile(*given: Any) -> None:  # noqa: ANN401
        # Between what was read and its writes. It gives up at once, where the API's would wait
        async with desk.session() as session:
            await session.execute(text("SET LOCAL lock_timeout = '50ms'"))
            with pytest.raises(OperationalError, match="lock timeout"):
                await execute(session, off, actor=Actor.YOU)
            await session.rollback()
        await keep(*given)

    monkeypatch.setattr(polling, "keep", turned_off_meanwhile)
    desk.box.receive("Kick-off", at=ago(hours=1))
    await desk.read()
    assert await desk.subjects() == ["Kick-off"]

    # Once it ended, nothing brings the mailbox's place back
    await desk.choose(on=False)
    await desk.read(NOW + MINUTE)
    assert await desk.mailbox() is None


async def test_nothing_in_spam_or_the_trash_is_ever_fetched(desk: MailDesk) -> None:
    box = desk.box
    unwanted = [box.receive("You won", labels=("SPAM",), at=ago(hours=1)), box.receive("Gone", at=ago(hours=1))]
    box.move(unwanted[1], add="TRASH")
    await desk.read()
    unwanted.append(box.receive("You won again", labels=("SPAM",), at=NOW))
    # It is in a thread that isn't
    thread = box.receive("Kept", at=NOW)
    unwanted.append(box.receive("Kept, but this one", thread=thread, labels=("TRASH",), at=NOW))
    await desk.read(NOW + MINUTE)
    async with desk.session() as session:
        mail = await open_mail(session, desk.jess.secrets, desk.account)
        for email_id in unwanted:
            assert await mail.read_email(email_id) is None
        found = await mail.read_thread(thread)
        assert found is not None
        assert len(found.emails) == 1
        assert await mail.search("won in:spam", 10) == ()

    assert await desk.subjects() == ["Kept"]
    assert set(box.given) == {thread}

    # Taken out of the trash, it is there again
    box.move(unwanted[1], take="TRASH")
    await desk.read(NOW + 2 * MINUTE)
    assert sorted(await desk.subjects()) == ["Gone", "Kept"]


async def test_no_text_nor_attachment_is_in_a_row_or_a_log(
    desk: MailDesk,
    migrated_database: ScratchDatabase,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    caplog.set_level(logging.DEBUG)
    text, html, attached = SECRETS_OF_AN_EMAIL
    email_id = desk.box.receive(
        "News", text, html=f"<p>{html}</p>", attachment=("story.pdf", attached.encode()), at=ago(hours=1)
    )
    with capture_logs() as events:
        await desk.read()
        async with desk.session() as session:
            mail = await open_mail(session, desk.jess.secrets, desk.account)
            email = await mail.read_email(email_id)
            assert email is not None
            (attachment,) = email.attachments
            assert await mail.read_attachment(email_id, attachment) == attached.encode()
            assert await mail.search("news", 5)
            assert await mail.read_thread(email_id)
        desk.jess.google.end_access()
        await desk.read(NOW + MINUTE)

    with migrated_database.owner_connection() as owner:
        tables = [t for (t,) in owner.execute("SELECT tablename::text FROM pg_tables WHERE schemaname = 'public'")]
        rows = "".join(str(owner.execute(f'SELECT to_jsonb(t)::text FROM "{t}" t').fetchall()) for t in tables)  # noqa: S608 # pyright: ignore[reportArgumentType, reportCallIssue]
    assert email_id in rows
    seen = rows + repr(events) + caplog.text + "".join(capsys.readouterr())
    # Gmail's own summary of the text among them, and the text as Gmail sends it
    kept = [*SECRETS_OF_AN_EMAIL, "The beginning of the text", *desk.box.attachments.values(), "story.pdf"]
    assert [each for each in kept if each in seen] == []


async def test_only_what_you_wrote_alone_is_your_words(desk: MailDesk) -> None:
    box = desk.box
    box.receive("Theirs", at=ago(hours=4))
    box.receive("Mine", labels=("SENT",), at=ago(hours=3))
    box.receive("Re: Theirs", labels=("SENT",), headers={"In-Reply-To": "<a@example.com>"}, at=ago(hours=2))
    # Someone writes your address in the `From`
    box.receive("Not mine", sender="alex.example@gmail.com", at=ago(hours=1))
    await desk.read()

    async with desk.session() as session:
        found = (await session.execute(select(EmailRow.subject, EmailRow.sent, EmailRow.untrusted))).all()
    assert {(subject, sent, untrusted) for subject, sent, untrusted in found} == {
        ("Theirs", False, True),
        ("Mine", True, False),
        ("Re: Theirs", True, True),
        ("Not mine", False, True),
    }


async def test_the_worker_reads_each_mailbox_that_is_due_and_only_while_mail_is_on(
    desk: MailDesk, settings: JessSettings
) -> None:
    desk.box.receive("Kick-off")

    async def queue() -> list[UUID]:
        async with desk.session() as session:
            return await queue_due_mail(session, clock.now())

    async def due() -> None:
        async with desk.session() as session:
            await session.execute(update(Mailbox).values(next_read_at=clock.now() - MINUTE))

    await due()
    assert await queue() == [desk.account]
    # Queued already, then read and not due yet
    await due()
    assert await queue() == []
    await run_worker(settings, wait=False, install_signal_handlers=False)
    box = await desk.mailbox()
    assert box is not None
    # It did read: the worker of the tests has no `secrets` to go through
    assert (box.failures, box.problem) == (1, "unreachable")

    await desk.choose(on=False)
    assert await queue() == []
    assert await desk.mailbox() is None
    # A read already under way finds it off
    desk.box.receive("Later")
    await desk.read()
    assert "Later" not in await desk.subjects()


async def test_the_marker_moves_with_the_mailbox_and_tells_nothing_when_mail_cannot_be_read(
    desk: MailDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(clock, "now", lambda: NOW)

    async def marker() -> str | None:
        async with desk.session() as session:
            return await mail_marker(session)

    assert await marker() is None
    await desk.read()
    first = await marker()
    await desk.read()
    assert first is not None
    assert await marker() == first
    desk.box.receive("Kick-off", at=NOW)
    await desk.read()
    assert await marker() not in (first, None)
    desk.jess.google.switched_off.add("gmail")
    await desk.read()
    assert await marker() is None


async def test_jesss_labels_are_made_once_and_found_again_when_renamed(desk: MailDesk) -> None:
    mine = {name: key for key, name in desk.box.labels.items() if name.startswith("Jess")}
    assert sorted(mine) == ["Jess", "Jess: follow", "Jess: manage"]
    desk.box.labels[mine["Jess: manage"]] = "Over to Jess"
    asked = desk.box.receive("Kick-off", labels=("INBOX", mine["Jess: manage"]), at=NOW)
    desk.box.receive("Re: Kick-off", thread=asked, at=NOW)

    assert (await desk.test())["problem"] is None

    assert len([name for name in desk.box.labels.values() if "Jess" in name]) == 3
    async with desk.session() as session:
        thread = await (await open_mail(session, desk.jess.secrets, desk.account)).read_thread(asked)
    assert thread is not None
    assert [each.headers.labels for each in thread.emails] == [{MailLabel.MANAGE}, frozenset()]
    assert thread.labels == {MailLabel.MANAGE}
