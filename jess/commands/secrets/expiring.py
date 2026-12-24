"""
Before a secret stops working (tech §6.1): one card, a week ahead, that opens where to replace it.

Saving a secret that expires queues the job `secrets.expiring` for a week before. A new value, or none any more, closes
the card; a job queued for an expiry that is no longer the secret's does nothing.
"""

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.answering import DismissDecision
from jess.commands.decisions.beside import Beside
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionState, DecisionView, database_now
from jess.commands.layer import Actor, Command, execute
from jess.commands.runs.cards import as_markdown, day
from jess.commands.secrets.accounts import account_beside
from jess.db.models import Decision
from jess.db.secret_models import SecretRow
from jess.jobs import defer_at, job
from shared.secrets_contract import Kind

WARN_BEFORE = timedelta(days=7)
MATTER = "secrets.expiring:"
# The answer that opens the secret in Settings, ready for its new value (web/src/routes/settings/connections-data.ts)
RENEW, LEAVE = "renew", "leave"


class SecretExpiring(DecisionKind):
    """Replace it, or Reconnect for a connection's: the app opens it. Leave it: it stops working on its day."""

    name = "secrets.expiring"
    template = Template.CHOOSE

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:  # noqa: ARG002
        return None

    async def beside(self, session: AsyncSession, card: DecisionView) -> Beside | None:
        """The account whose sign-in it is: Reconnect goes straight to it. None for a key of no account."""
        secret_id = UUID(card.matter_key.removeprefix(MATTER))
        query = select(SecretRow.connection).where(SecretRow.id == secret_id, SecretRow.kind == Kind.OAUTH_TOKEN)
        connection = (await session.execute(query)).scalar_one_or_none()
        return None if connection is None else await account_beside(session, UUID(connection.partition(":")[2]))


register_kind(SecretExpiring())


async def warn_before(session: AsyncSession, secret_id: UUID, expires_at: datetime) -> None:
    """Queue the warning, for now when less than a week is left."""
    arguments = {"secret_id": str(secret_id), "expires_at": expires_at.isoformat()}
    await defer_at(session, expires_at - WARN_BEFORE, warn_expiring, **arguments)


@job(name="secrets.expiring")
async def warn_expiring(session: AsyncSession, secret_id: str, expires_at: str) -> None:
    row = (await session.execute(select(SecretRow).where(SecretRow.id == UUID(secret_id)))).scalar_one_or_none()
    if row is None or row.expires_at is None or row.expires_at != datetime.fromisoformat(expires_at):
        return
    verb = "stopped" if row.expires_at <= await database_now(session) else "stops"
    renew = "Replace it" if row.standalone else "Reconnect"
    payload = ChoosePayload(
        title=f"{row.name} {verb} working on {await day(session, row.expires_at)}",
        line=as_markdown(f"{row.purpose}. To get a new one: {row.get_again}"),
        options=[Option(key=RENEW, label=renew), Option(key=LEAVE, label="Leave it")],
    )
    card = RaiseDecision(
        kind=SecretExpiring.name,
        matter_key=f"{MATTER}{row.id}",
        material=row.expires_at.isoformat(),
        payload=payload,
        decide_by=row.expires_at,
    )
    await execute(session, card, actor=Actor.JESS)


async def close_warning(session: AsyncSession, secret_id: UUID) -> None:
    """The secret was replaced or deleted: its card has nothing left to ask."""
    statement = select(Decision).where(
        Decision.matter_key == f"{MATTER}{secret_id}", Decision.state == DecisionState.OPEN
    )
    if (card := (await session.execute(statement)).scalar_one_or_none()) is not None:
        await execute(session, DismissDecision(decision_id=card.id, version=card.version), actor=Actor.SYSTEM)
