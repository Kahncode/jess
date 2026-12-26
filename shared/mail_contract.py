"""
Mail, as `jess` and the `secrets` container say it to each other (tech §5.1): its labels, and the send probe (tech §1.5).

Nothing here is Google's own: its addresses are in `jess_secrets.google.mail`.
"""

from enum import StrEnum

from shared.secrets_contract import Data


class MailLabel(StrEnum):
    """The labels that hand a thread to Jess (features §14). Stored: never rename one."""

    # The thread becomes a task
    TASK = "task"
    # Jess owns the thread and drafts its replies
    MANAGE = "manage"
    # Jess watches for a reply
    FOLLOW = "follow"


# What each is called in your mailbox when Jess makes it. You may rename it: Jess finds it again by its id
LABEL_NAMES = {MailLabel.TASK: "Jess", MailLabel.MANAGE: "Jess: manage", MailLabel.FOLLOW: "Jess: follow"}


class CanSend(StrEnum):
    """Whether an account's token could send mail, whatever the broker lets out. Stored: never rename one."""

    NO = "no"
    YES = "yes"
    # An answer that proves neither
    NOT_VERIFIED = "not_verified"


class SendProbe(Data):
    """What the send probe found. It never sends: neither of its two requests has anything to send."""

    can_send: CanSend
