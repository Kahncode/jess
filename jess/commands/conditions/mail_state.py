"""What a condition on a thread of emails keeps (tech §3.3), and how it is said. The check is `jess.commands.mail_follow_ups.condition`."""

from datetime import datetime
from typing import Self

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.calendar_reads import FRESH
from jess.db.connection_models import Connection
from jess.db.mail_models import EmailRow, Mailbox
from jess.db.reminder_models import Condition

MAIL_REPLIED = "mail.replied"
_SAID = 200


class ThreadState(BaseModel):
    model_config = ConfigDict(frozen=True)
    subject: str
    # The last answer seen, and who wrote it. None: nobody answered yet
    answer_at: datetime | None = None
    who: str | None = None

    @classmethod
    def of(cls, subject: str, answer: EmailRow | None) -> Self:
        if answer is None:
            return cls(subject=subject[:_SAID])
        who = answer.sender_name or answer.sender or "Someone"
        return cls(subject=subject[:_SAID], answer_at=answer.at, who=who[:_SAID])


def thread_state(saved: str | None) -> ThreadState | None:
    return None if saved is None else ThreadState.model_validate_json(saved)


def answer_waits_for(state: ThreadState | None) -> str:
    """After "when"."""
    return f"someone answers “{state.subject}”" if state and state.subject else "someone answers the email"


def answer_came(state: ThreadState) -> str:
    who = state.who or "Someone"
    return f"{who} answered “{state.subject}”" if state.subject else f"{who} answered"


async def mailbox_unread(session: AsyncSession, condition: Condition, now: datetime) -> bool:
    """Its mailbox can't be read now, or wasn't lately: an answer may be in it."""
    if condition.kind != MAIL_REPLIED:
        return False
    query = (
        select(Mailbox.connection_id)
        .join(Connection, Connection.id == Mailbox.connection_id)
        .where(Connection.account_id == condition.account_id, Connection.mail)
    )
    query = query.where(Mailbox.problem.is_(None), Connection.problem.is_(None), Mailbox.complete_at >= now - FRESH)
    return (await session.execute(query)).first() is None
