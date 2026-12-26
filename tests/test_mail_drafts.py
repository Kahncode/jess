"""Jess's drafts in the mailbox (D142): changed in place, and never over an edit of yours."""

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import func, select

from jess.commands.mail.drafts import change_draft, delete_draft, read_draft, write_draft
from jess.db.database import Database
from jess.db.mail_models import MailDraftRow
from jess.providers.mail import DraftChangedError, DraftContent
from jess.settings import JessSettings
from tests.mail_desk import NOW, MailDesk, mail_desk

MONDAY = DraftContent(to=("marta@example.com",), subject="Re: Kick-off", text="Monday works.")
TUESDAY = MONDAY.model_copy(update={"text": "Tuesday works."})


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[MailDesk]:
    async with mail_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def write(desk: MailDesk, content: DraftContent = MONDAY) -> tuple[UUID, str]:
    async with desk.session() as session:
        row = await write_draft(session, desk.jess.secrets, desk.account, content)
        return row.id, row.external_id


async def test_a_draft_is_written_in_its_thread_changed_in_place_and_deleted(desk: MailDesk) -> None:
    thread = desk.box.receive(at=NOW)
    draft_id, name = await write(desk, MONDAY.model_copy(update={"thread_id": thread}))
    async with desk.session() as session:
        await change_draft(session, desk.jess.secrets, draft_id, TUESDAY.model_copy(update={"thread_id": thread}))
    async with desk.session() as session:
        draft = await read_draft(session, desk.jess.secrets, draft_id)

    assert draft is not None
    assert draft.content is not None
    assert (draft.content.text, draft.content.to, draft.content.thread_id) == ("Tuesday works.", MONDAY.to, thread)
    assert list(desk.box.drafts) == [name]

    async with desk.session() as session:
        await delete_draft(session, desk.jess.secrets, draft_id)
        assert await session.scalar(select(func.count()).select_from(MailDraftRow)) == 0
    assert desk.box.drafts == {}
    # The email it answered is still there
    assert thread in desk.box.messages


async def test_a_draft_you_edited_meanwhile_keeps_your_text(desk: MailDesk) -> None:
    draft_id, name = await write(desk)
    desk.box.put_draft(name, {"To": "marta@example.com", "Subject": "Re: Kick-off"}, "Neither, sorry.")

    async with desk.session() as session:
        with pytest.raises(DraftChangedError):
            await change_draft(session, desk.jess.secrets, draft_id, TUESDAY)
        with pytest.raises(DraftChangedError):
            await delete_draft(session, desk.jess.secrets, draft_id)
        yours = await read_draft(session, desk.jess.secrets, draft_id)
        assert yours is not None
        assert yours.content is not None
        assert yours.content.text == "Neither, sorry."
        # Jess goes on from what you wrote
        polished = yours.content.model_copy(update={"text": "Neither works, sorry."})
        await change_draft(session, desk.jess.secrets, draft_id, polished, seen=yours.ref.version)
        await change_draft(session, desk.jess.secrets, draft_id, TUESDAY)


async def test_a_draft_you_sent_or_deleted_is_not_written_again(desk: MailDesk) -> None:
    draft_id, name = await write(desk)
    desk.box.delete_draft(name)

    async with desk.session() as session:
        assert await read_draft(session, desk.jess.secrets, draft_id) is None
        with pytest.raises(DraftChangedError):
            await change_draft(session, desk.jess.secrets, draft_id, TUESDAY)
    assert desk.box.drafts == {}
