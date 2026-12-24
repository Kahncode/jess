"""What the Inbox shows beside a card about an account (features §18b): which one, and what is known of it."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.beside import ConnectionBeside
from jess.db.connection_models import Connection, ConnectionRead
from jess.db.secret_models import SecretRow
from jess.providers.problems import Problem
from shared.secrets_contract import Kind
from shared.sign_in_contract import Provider, connection_name


def account_label(provider: str, kind: str) -> str:
    """What an account is called, whatever its address: "Google, work account"."""
    return f"{provider.capitalize()}, {kind} account"


async def account_beside(session: AsyncSession, connection_id: UUID) -> ConnectionBeside | None:
    """The account, None once it was removed."""
    query = (
        select(Connection, ConnectionRead.last_read_at)
        .outerjoin(ConnectionRead, ConnectionRead.connection_id == Connection.id)
        .where(Connection.account_id.is_not(None))
        .order_by(Connection.created_at, Connection.id)
        .execution_options(populate_existing=True)
    )
    accounts = {row.id: (row, read_at) for row, read_at in (await session.execute(query)).all()}
    if connection_id not in accounts:
        return None
    row, last_read_at = accounts[connection_id]
    token = SecretRow.connection == connection_name(Provider(row.provider), row.id)
    ends_at = select(SecretRow.expires_at).where(token, SecretRow.kind == Kind.OAUTH_TOKEN).limit(1)
    name = account_label(row.provider, row.kind)
    return ConnectionBeside(
        connection_id=row.id,
        name=name,
        address=None if row.name == name else row.name,
        account=row.kind,
        problem=Problem(row.problem) if row.problem else None,
        since=row.broken_since,
        ends_at=(await session.execute(ends_at)).scalar_one_or_none(),
        last_read_at=last_read_at,
        working=[
            account_label(each.provider, each.kind)
            for each, _ in accounts.values()
            if each.id != row.id and each.problem is None
        ],
    )
