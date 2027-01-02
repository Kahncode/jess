"""
The automatic reply of a mailbox (D207), which `jess` declares and `secrets` compares with the request that sets it.

It answers whoever writes, so it changes only by your yes to exactly this, or your undo. No trust rule allows it.
"""

import hashlib
from enum import StrEnum
from typing import Annotated, Self

from pydantic import AwareDatetime, StringConstraints, model_validator

from shared.secrets_contract import Data

_Text = Annotated[str, StringConstraints(max_length=100_000)]


class ReplyAction(StrEnum):
    """What an effect does to the automatic reply. Stored: never rename one."""

    TURN_ON = "mail.auto_reply"
    TURN_OFF = "mail.auto_reply_off"
    # Your undo of either
    PUT_BACK = "mail.auto_reply_back"


class AutoReply(Data):
    """All of it, as the mailbox holds it: also one you wrote there, so that it can be put back as it was."""

    on: bool
    # What goes before the subject of the email it answers
    subject: _Text = ""
    text: _Text = ""
    # Of one you wrote in the mailbox: it goes in place of `text`. Jess writes none
    html: _Text = ""
    contacts_only: bool = False
    # Of a work account: nobody outside the organization
    organization_only: bool = False
    # To the millisecond. It answers what comes from the first to just before the second
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _forward(self) -> Self:
        if self.starts_at and self.ends_at and self.starts_at >= self.ends_at:
            msg = "An automatic reply ends after it starts"
            raise ValueError(msg)
        return self

    @property
    def version(self) -> str:
        """Another one after any change: the mailbox has none of its own."""
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()
