"""The secrets as Settings lists them: everything but their values (features §18b)."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.secrets.refusals import SecretNotFoundError
from jess.db.secret_models import SecretRow
from shared.secrets_contract import Kind


class SecretView(BaseModel):
    id: UUID
    name: str
    # What it is for, in plain words
    purpose: str
    kind: Kind
    # Who may use it: a connection or, when `standalone`, the part of Jess that does
    connection: str
    # It belongs to no connection: listed under Keys and logins
    standalone: bool
    space_id: UUID | None
    scopes: list[str]
    # The only places it may be sent
    allowed_hosts: list[str]
    # How to get it again
    get_again: str
    created_at: datetime
    # When its value was last saved
    saved_at: datetime
    last_used_at: datetime | None
    expires_at: datetime | None
    # Since when the vault no longer holds it, on the reconnect checklist, and when it was tested working again
    missing_since: datetime | None
    back_at: datetime | None

    @property
    def waiting(self) -> bool:
        """To bring back: what needs it waits."""
        return self.missing_since is not None and self.back_at is None


async def list_secrets(session: AsyncSession) -> list[SecretView]:
    """Every secret, the oldest first."""
    rows = await session.execute(select(SecretRow).order_by(SecretRow.created_at, SecretRow.id))
    return [SecretView.model_validate(row, from_attributes=True) for row in rows.scalars()]


async def read_secret(session: AsyncSession, secret_id: UUID) -> SecretView:
    statement = select(SecretRow).where(SecretRow.id == secret_id).execution_options(populate_existing=True)
    row = (await session.execute(statement)).scalar_one_or_none()
    if row is None:
        raise SecretNotFoundError
    return SecretView.model_validate(row, from_attributes=True)
