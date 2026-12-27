"""
Whether Jess writes a reply by itself (features §14): on the trust ladder, asked once for each thread.

New emails sorted as waiting for an answer are looked at once each. A yes begins the run that writes, and holds for the
thread: its later emails are answered without asking again. A no is final for the thread, until you bring it up. The
label "Jess: manage" is a yes too (`jess.commands.mail_follow_ups`).
Asked for in a chat, a reply is written at once (`jess.tools.mail`).
"""

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import ClassVar
from uuid import UUID

from sqlalchemy import exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.connections.views import read_row, vault_name
from jess.commands.decisions.templates import Fact, PlainText
from jess.commands.effects.actions import (
    Declared,
    Doing,
    Effect,
    EffectFailedError,
    TargetState,
    register_effect,
)
from jess.commands.effects.doing import act
from jess.commands.effects.requesting import DeclinedError, RequestEffect
from jess.commands.mail_follow_ups.standing import managed_in
from jess.commands.runs.agents import queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind
from jess.db.connection_models import Connection
from jess.db.effect_models import EffectRow
from jess.db.mail_models import EmailRow
from jess.db.mail_sorting_models import SortedEmail
from shared.core.logging import get_logger
from shared.secrets_contract import Connection as ConnectionName
from shared.sign_in_contract import Permission, Provider

# Older ones were answered, or let go
_RECENT = timedelta(days=3)
# In one go: each is a card, or a draft
_MOST = 10
_LINE = 200


@register_effect
class WriteReply(Effect):
    """It writes in your mailbox alone: what it leaves is a draft."""

    action = "mail.write_reply"
    provider: ClassVar[Provider | None] = Provider.GOOGLE
    does = "write a reply when someone expects one"
    happened, did_not = "It was written", "It wasn't"
    yes_label, no_label = "Write it", "No reply"
    connection: ConnectionName
    connection_id: UUID
    space_id: UUID
    account: PlainText
    # Of `emails`, and its thread at the provider
    email_id: UUID
    thread_id: str
    # Someone else's words, shown on the card alone
    sender: PlainText
    subject: PlainText

    def declare(self, target: TargetState | None) -> Declared:  # noqa: ARG002
        return Declared(
            connection=self.connection,
            space_id=self.space_id,
            target=f"thread:{self.thread_id}",
            reaches_others=False,
            undoable=True,
        )

    def title(self) -> str:
        return "Write a reply"

    def facts(self, target: TargetState | None) -> list[Fact]:  # noqa: ARG002
        lines = {"Account": self.account, "To": self.sender, "Subject": self.subject}
        return [Fact(label=label, value=value) for label, value in lines.items()]

    def for_checker(self, target: TargetState | None) -> list[Fact]:  # noqa: ARG002 - it reaches nobody
        return []

    async def perform(self, doing: Doing) -> None:
        async with doing.work.outside_run().transaction() as session:
            if not await begin(session, self.email_id):
                words = "The email isn't there any more"
                raise EffectFailedError(words)


async def begin(session: AsyncSession, email_id: UUID) -> bool:
    """Queue the run that writes the reply."""
    from jess.commands.mail_replies.reply_run import write_reply  # noqa: PLC0415 - which offers what it wrote

    if (await session.execute(select(SortedEmail.email_id).where(SortedEmail.email_id == email_id))).first() is None:
        return False
    run_id = await queue_run(session, write_reply, NewRun(RunKind.MODEL, "background", tainted=True))
    noted = update(SortedEmail).where(SortedEmail.email_id == email_id).values(reply_run_id=run_id)
    await session.execute(noted)
    return True


async def offer_replies(held: HeldRun, connection_id: UUID, now: datetime) -> None:
    """Noted before it is asked: cut short, an email has no card rather than two."""
    async with held.record.transaction() as session:
        account = await read_row(session, connection_id)
        if not (account.mail and Permission.MAIL_DRAFTS.value in account.granted):
            return
        # Your label on a thread is a yes, unless you paused it
        managed = await managed_in(session, connection_id)
        waiting = [e for e in await _waiting(session, connection_id, now) if e.thread_id not in managed.held]
        asked = update(SortedEmail).where(SortedEmail.email_id.in_([each.id for each in waiting]))
        await session.execute(asked.values(reply_asked_at=now))
        allowed = managed.threads | await _allowed(session, vault_name(account), waiting)
        for each in waiting:
            if each.thread_id in allowed:
                await begin(session, each.id)
    for each in waiting:
        if each.thread_id not in allowed:
            await _ask(held, account, each)


async def _waiting(session: AsyncSession, connection_id: UUID, now: datetime) -> Sequence[EmailRow]:
    """The last email of each thread that waits for your answer, the oldest first."""
    later = aliased(EmailRow)
    query = (
        select(EmailRow)
        .join(SortedEmail, SortedEmail.email_id == EmailRow.id)
        .where(EmailRow.connection_id == connection_id, EmailRow.at >= now - _RECENT)
        .where(SortedEmail.reply_asked_at.is_(None), SortedEmail.calls_for.contains(["reply"]))
        .where(~EmailRow.sent, ~EmailRow.automatic)
        .where(
            ~exists().where(
                later.connection_id == EmailRow.connection_id,
                later.thread_id == EmailRow.thread_id,
                later.at > EmailRow.at,
            )
        )
    )
    return (await session.execute(query.order_by(EmailRow.at).limit(_MOST))).scalars().all()


async def _allowed(session: AsyncSession, connection: str, emails: Sequence[EmailRow]) -> set[str]:
    """The threads you said yes for."""
    targets = {f"thread:{each.thread_id}": each.thread_id for each in emails}
    query = select(EffectRow.target).where(
        EffectRow.connection == connection,
        EffectRow.action == WriteReply.action,
        EffectRow.target.in_(targets),
        EffectRow.allowed_by == "approval",
        EffectRow.state == "done",
    )
    return {targets[each] for each in (await session.execute(query)).scalars()}


async def _ask(held: HeldRun, account: Connection, email: EmailRow) -> None:
    effect = WriteReply(
        connection=vault_name(account),
        connection_id=account.id,
        space_id=account.space_id,
        account=account.name[:_LINE],
        email_id=email.id,
        thread_id=email.thread_id,
        sender=(email.sender_name or email.sender or "Nobody named")[:_LINE].strip() or "Nobody named",
        subject=email.subject[:_LINE].strip() or "No subject",
    )
    try:
        await act(held.work(frozenset({RequestEffect.command})), held.client, effect)
    except DeclinedError, EffectFailedError:
        get_logger().info("No reply is written", run=str(held.id))
