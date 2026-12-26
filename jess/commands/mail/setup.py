"""
What a mailbox needs once (tech §5.1, §1.5): Jess's labels, and to know whether its token could send.

Done after each sign-in and at the setup's test; the polling does what is still left, such as when Gmail was switched off.
"""

import contextlib
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.broker import mail_through
from jess.commands.connections.reading import ProblemView, signed_in
from jess.commands.connections.views import mail_choice, read_row, vault_name
from jess.commands.decisions.views import database_now
from jess.commands.layer import CommandError
from jess.commands.mail.opening import known_labels, open_mail, signed_in_for, wait_for_mail
from jess.commands.secrets.client import SecretsClient
from jess.db.connection_models import Connection
from jess.db.mail_models import Mailbox, MailLabelRow
from jess.db.user import require_user
from jess.providers.mail import DraftChangedError, DraftContent
from jess.providers.problems import PermissionMissingError, ProviderError
from shared.core.logging import get_logger
from shared.mail_contract import CanSend, MailLabel
from shared.sign_in_contract import MAIL, Permission

_TEST_DRAFT = DraftContent(
    subject="A test of Jess's", text="Written to see that drafts work. If it is still here, you can delete it."
)


class MailTest(BaseModel):
    # What is wrong with the mail alone, None once it was read, has its labels and a draft was written and removed
    problem: ProblemView | None
    # Whether the sign-in could send mail (tech §1.5). Whatever it says, nothing is sent without your yes or a rule
    can_send: CanSend


async def try_mail(
    session: AsyncSession, client: SecretsClient, connection_id: UUID, *, drafts: bool = False
) -> MailTest | None:
    """
    Set the mailbox up and look at it once. None: you left mail out.

    `drafts`: write a draft and remove it too, as the setup's test does. A caller that writes the account first calls
    `wait_for_mail` before that.
    """
    await wait_for_mail(session, connection_id)
    row = await read_row(session, connection_id)
    if not row.mail:
        return None
    can_send = await probe(session, client, row)
    problem: ProblemView | None = None
    try:
        await (await open_mail(session, client, connection_id)).position()
        if drafts:
            await _try_draft(session, client, connection_id)
        await ready_labels(session, client, connection_id)
        await _check_granted(session, client, row)
    except ProviderError as error:
        problem = ProblemView.of(error)
    # Looked at, so its first read is now
    values = {"can_send": can_send, "next_read_at": await database_now(session)}
    await save_mailbox(session, connection_id, values)
    return MailTest(problem=problem, can_send=can_send)


async def set_up_rest(session: AsyncSession, client: SecretsClient, connection_id: UUID, now: datetime) -> None:
    """Whatever isn't done yet. Raises a `ProviderError`."""
    query = select(Mailbox.can_send).where(Mailbox.connection_id == connection_id)
    if (await session.execute(query)).scalar_one_or_none() is None:
        can_send = await probe(session, client, await read_row(session, connection_id))
        await save_mailbox(session, connection_id, {"can_send": can_send, "next_read_at": now})
    if await known_labels(session, connection_id):
        return
    try:
        await ready_labels(session, client, connection_id)
    except PermissionMissingError:
        # Left out at the sign-in: mail is read without them
        get_logger().info("A mailbox has no labels of Jess's: the permission is missing")


async def ready_labels(session: AsyncSession, client: SecretsClient, connection_id: UUID) -> None:
    """Jess's labels are in the mailbox: found by the id kept, else by name, else made."""
    account = await signed_in_for(session, client, connection_id, Permission.MAIL_LABELS)
    ready = await mail_through(client, account).ready_labels(await known_labels(session, connection_id))
    user_id = await require_user(session)
    rows = [
        {"connection_id": connection_id, "label": MailLabel(label), "user_id": user_id, "external_id": external_id}
        for label, external_id in ready.items()
    ]
    statement = insert(MailLabelRow).values(rows)
    key = [MailLabelRow.connection_id, MailLabelRow.label]
    await session.execute(
        statement.on_conflict_do_update(index_elements=key, set_={"external_id": statement.excluded.external_id})
    )


async def probe(session: AsyncSession, client: SecretsClient, row: Connection) -> CanSend:
    """The send probe (tech §1.5), by `secrets`. It never sends."""
    try:
        return (await client.probe_sending(await require_user(session), vault_name(row))).can_send
    except CommandError as error:
        get_logger().warning("The send probe couldn't be made", error=error.code)
        return CanSend.NOT_VERIFIED


async def _check_granted(session: AsyncSession, client: SecretsClient, row: Connection) -> None:
    granted = (await signed_in(session, client, row)).granted
    asked = (each for each in mail_choice(row).permissions() if each in MAIL)
    if (missing := next((each for each in asked if each not in granted), None)) is not None:
        raise PermissionMissingError(missing)


async def _try_draft(session: AsyncSession, client: SecretsClient, connection_id: UUID) -> None:
    mail = await open_mail(session, client, connection_id, Permission.MAIL_DRAFTS)
    made = await mail.create_draft(_TEST_DRAFT)
    # Changed or deleted by you in the moment between: it is yours
    with contextlib.suppress(DraftChangedError):
        await mail.delete_draft(made.external_id, made.version)


async def save_mailbox(session: AsyncSession, connection_id: UUID, values: dict[str, Any]) -> None:
    """`values`: columns of `mailboxes`, `next_read_at` among them."""
    row = insert(Mailbox).values(
        **{"failures": 0} | values, connection_id=connection_id, user_id=await require_user(session)
    )
    await session.execute(row.on_conflict_do_update(index_elements=[Mailbox.connection_id], set_=values))
