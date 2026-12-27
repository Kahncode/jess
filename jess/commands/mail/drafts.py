"""
Jess's drafts in your mailbox (D142): one draft for each thing to say, changed in place.

Each is kept with the version Jess wrote last. A change or a deletion names the version it is of, and `secrets` reads
the draft again just before: when you changed it since, nothing is written, and your text stays as it is. To go on from
your edit, read the draft and name the version you read.
"""

import uuid
from uuid import UUID

from sqlalchemy import delete, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import NotFoundError
from jess.commands.mail.opening import open_mail
from jess.commands.secrets.client import SecretsClient
from jess.db.mail_models import MailDraftRow
from jess.db.user import require_user
from jess.providers.mail import Draft, DraftContent
from shared.sign_in_contract import Permission


class DraftNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such draft")


async def write_draft(
    session: AsyncSession, client: SecretsClient, connection_id: UUID, content: DraftContent
) -> MailDraftRow:
    """A new draft in the account's mailbox. Raises a `ProviderError`; it may then have been made all the same."""
    made = await (await open_mail(session, client, connection_id, Permission.MAIL_DRAFTS)).create_draft(content)
    values = {"external_id": made.external_id, "thread_id": made.thread_id, "version": made.version}
    ids = {"id": uuid.uuid7(), "user_id": await require_user(session), "connection_id": connection_id}
    query = insert(MailDraftRow).values(**ids, **values).returning(MailDraftRow)
    return (await session.execute(query)).scalar_one()


async def read_draft(session: AsyncSession, client: SecretsClient, draft_id: UUID) -> Draft | None:
    """As it is now in the mailbox, with your edits. None: you sent or deleted it."""
    row = await _row(session, draft_id)
    mail = await open_mail(session, client, row.connection_id, Permission.MAIL_DRAFTS)
    return await mail.read_draft(row.external_id)


async def change_draft(
    session: AsyncSession, client: SecretsClient, draft_id: UUID, content: DraftContent, *, seen: str | None = None
) -> None:
    """
    Write it again. Raises `DraftChangedError` when it isn't the version Jess wrote last, or the one `seen` names.

    `seen`: the version of your edit, once this content was made from it.
    """
    row = await _row(session, draft_id)
    mail = await open_mail(session, client, row.connection_id, Permission.MAIL_DRAFTS)
    made = await mail.change_draft(row.external_id, seen or row.version, content)
    values = {"version": made.version, "thread_id": made.thread_id}
    await session.execute(update(MailDraftRow).where(MailDraftRow.id == row.id).values(**values))


async def delete_draft(session: AsyncSession, client: SecretsClient, draft_id: UUID, *, keep_row: bool = False) -> None:
    """
    Take it out of the mailbox. Raises `DraftChangedError` when you changed it: it is yours then.

    `keep_row`: of one that was sent, whose row says so.
    """
    row = await _row(session, draft_id)
    mail = await open_mail(session, client, row.connection_id, Permission.MAIL_DRAFTS)
    await mail.delete_draft(row.external_id, row.version)
    if not keep_row:
        await session.execute(delete(MailDraftRow).where(MailDraftRow.id == row.id))


async def _row(session: AsyncSession, draft_id: UUID) -> MailDraftRow:
    """Held until the transaction ends, so two changes take turns."""
    query = select(MailDraftRow).where(MailDraftRow.id == draft_id).with_for_update()
    row = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
    if row is None:
        raise DraftNotFoundError
    return row
