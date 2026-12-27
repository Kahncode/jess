"""What an effect says of an email: all that a draft would send, and the thread it goes in."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict

from shared.effect_contract import Address
from shared.mail_contract import SentFile


class FrozenData(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class EmailTold(FrozenData):
    """The email a draft would send, as it is in the mailbox now."""

    to: tuple[Address, ...] = ()
    cc: tuple[Address, ...] = ()
    bcc: tuple[Address, ...] = ()
    subject: str
    text: str
    # The digest of its HTML form, which says the same
    html: str | None = None
    files: tuple[SentFile, ...] = ()


class ThreadRef(BaseModel, frozen=True):
    """A thread of an account's mail, by the provider's id."""

    connection_id: UUID
    thread_id: str
