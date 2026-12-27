"""One email as it is in the mailbox now, to show you beside a card: its text is kept nowhere."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.views import read_row
from jess.commands.layer import CommandError, NotFoundError
from jess.commands.mail.opening import open_mail
from jess.commands.secrets.client import SecretsClient
from jess.db.mail_models import EmailRow
from jess.providers.problems import ProviderError
from jess.providers.registry import mail_page
from shared.sign_in_contract import Provider

_LENGTH = 10_000


class EmailShown(BaseModel):
    """Someone else's words, the name and the subject too: only ever text."""

    sender: str | None
    sender_name: str
    subject: str
    at: datetime
    # You sent it
    yours: bool
    # Without what it quotes of yours
    text: str
    # There is more of it, in the mailbox
    cut: bool
    link: str


class NoSuchEmailError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("The email isn't there any more")


class MailUnreadError(CommandError):
    code = "mail_unread"

    def __init__(self) -> None:
        super().__init__("I can't read this mailbox now")


async def show_email(session: AsyncSession, client: SecretsClient, email_id: UUID) -> EmailShown:
    if (row := await session.get(EmailRow, email_id)) is None:
        raise NoSuchEmailError
    address = (await read_row(session, row.connection_id)).name
    try:
        email = await (await open_mail(session, client, row.connection_id)).read_email(row.external_id)
    except ProviderError as error:
        raise MailUnreadError from error
    if email is None:
        raise NoSuchEmailError
    text = "\n".join(each.text for each in email.text if each.yours is email.headers.sent).strip()
    of_email = {name: getattr(row, name) for name in ("sender", "sender_name", "subject", "at")}
    link = mail_page(Provider.GOOGLE, row.thread_id, address)
    return EmailShown(**of_email, yours=email.headers.sent, text=text[:_LENGTH], cut=len(text) > _LENGTH, link=link)
