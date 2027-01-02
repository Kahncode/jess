"""
What Jess did to an automatic reply, and your undo of it (tech §2.7, D207).

Each change is a row in a change set of its own. Undoing that puts back the whole reply that was there, in the mailbox
first: your undo is its own yes, for that one reply, so it makes a grant, used at once. Never in a run.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Self
from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.auto_reply.away import Away
from jess.commands.auto_reply.opening import open_auto_reply
from jess.commands.changes import ChangedSince
from jess.commands.connections.views import read_row, vault_name
from jess.commands.layer import Command, CommandError, Done
from jess.commands.secrets.calling import Sent
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import EffectNotAllowedError, SecretsUnavailableError, VaultCannotOpenError
from jess.commands.undo import ChangedSinceError
from jess.db.auto_reply_models import AutoReplyRow, AutoReplyTie
from jess.db.change_models import Change
from jess.db.connection_models import Connection
from jess.db.user import require_user
from jess.providers.problems import ProviderError
from jess.providers.writing import WriteError
from shared.effect_contract import Claim, Grant
from shared.reply_contract import AutoReply, ReplyAction

_GOOD_FOR = timedelta(minutes=5)


def target_of(connection_id: UUID) -> str:
    return f"auto_reply:{connection_id}"


class ReplyNotPutBackError(CommandError):
    code = "auto_reply_not_put_back"

    def __init__(self) -> None:
        super().__init__("I couldn't change this mailbox: look at the account in Connections, then try again")


class RecordReply(Command[None]):
    """Turned on, changed or off. Apart from its run's other changes: undone, only the reply goes back."""

    command = "auto_reply.record"
    apart = True
    effect_id: UUID
    connection_id: UUID
    space_id: UUID
    before: AutoReply
    after: AutoReply
    # None: `following` ties it, now or once there is some
    away: Away | None = None
    # What was done, in plain words
    summary: str

    async def apply(self, session: AsyncSession) -> Done[None]:
        reply_id, user_id = uuid.uuid7(), await require_user(session)
        ids = {"id": reply_id, "user_id": user_id, "effect_id": self.effect_id}
        values = {
            "connection_id": self.connection_id,
            "before": self.before.model_dump(mode="json"),
            "after": self.after.model_dump(mode="json"),
            "answers_until": self.after.ends_at if self.after.on else None,
        }
        await session.execute(insert(AutoReplyRow).values(**ids, **values))
        if self.away:
            tie = insert(AutoReplyTie).values(reply_id=reply_id, user_id=user_id, **self.away.model_dump())
            await session.execute(tie)
        return Done(self.summary, None, space_id=self.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.mail.choosing import ChooseMail  # noqa: PLC0415 - only its example

        connection = await read_row(session, (await ChooseMail.example(session)).connection_id)
        starts_at, ends_at = datetime(2027, 2, 3, tzinfo=UTC), datetime(2027, 2, 11, tzinfo=UTC)
        return cls(
            effect_id=uuid.uuid7(),
            connection_id=connection.id,
            space_id=connection.space_id,
            before=AutoReply(on=False),
            after=AutoReply(on=True, text="I am away.", starts_at=starts_at, ends_at=ends_at),
            away=Away(calendar_id="alex@example.com", event_id="away", starts_at=starts_at, ends_at=ends_at),
            summary="Turned on an automatic reply",
        )


async def replies_of(session: AsyncSession, change_set_id: UUID) -> list[AutoReplyRow]:
    """Those a change set recorded."""
    added = select(Change.row_id).where(
        Change.change_set_id == change_set_id, Change.table_name == AutoReplyRow.__tablename__, Change.before.is_(None)
    )
    return list((await session.execute(select(AutoReplyRow).where(AutoReplyRow.id.in_(added)))).scalars())


async def put_back(session: AsyncSession, client: SecretsClient, row: AutoReplyRow) -> None:
    """
    The reply that was there, if it is still as Jess left it: one you changed in Gmail since is yours.

    Raises `ChangedSinceError` then, or `ReplyNotPutBackError`.
    """
    connection = await read_row(session, row.connection_id)
    before, after = AutoReply.model_validate(row.before), AutoReply.model_validate(row.after)
    try:
        now = await (await open_auto_reply(session, client, connection.id)).read()
        if now == before:
            return
        if now != after:
            raise ChangedSinceError([ChangedSince(AutoReplyRow.__tablename__, row.id, "changed")])
        allowed = client.for_effect(await _allowed(session, client, connection, before, now.version), Sent())
        await (await open_auto_reply(session, allowed, connection.id)).change(before)
    except ProviderError, WriteError, EffectNotAllowedError, SecretsUnavailableError, VaultCannotOpenError:
        raise ReplyNotPutBackError from None


async def _allowed(
    session: AsyncSession, client: SecretsClient, connection: Connection, reply: AutoReply, version: str
) -> Claim:
    grant_id, expires_at = uuid.uuid7(), datetime.now(UTC) + _GOOD_FOR
    same = {
        "action": ReplyAction.PUT_BACK,
        "target": target_of(connection.id),
        "version": version,
        "digest": reply.version,
        "reply": reply,
    }
    whose = {"user": await require_user(session), "connection": vault_name(connection), "expires_at": expires_at}
    await client.keep_grant(Grant.model_validate(same | whose | {"id": grant_id}))
    asked = {"reaches_others": reply.on, "undoable": True, "tainted": False, "answers_you": False}
    return Claim.model_validate({"space": connection.space_id, "grant": grant_id} | same | asked)
