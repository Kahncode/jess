"""
Devices and passkeys (tech §1.9): as Settings lists them, what the app says of its device, signing out a device, and removing a passkey.

Removing a passkey removes the sessions it opened in the same statement (the foreign key cascades), so those devices are
signed out at once. The database refuses to remove the last passkey (`jess_keep_one_passkey`), even when two removals
come together.
"""

import re
from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, BeforeValidator
from sqlalchemy import delete, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import CommandError, NotFoundError
from jess.db.access_tables import Passkey, SignInSession

# The SQLSTATE `jess_keep_one_passkey` raises
LAST_PASSKEY = "JS002"
MODEL_MAX_LENGTH = 64


class LastPasskeyError(CommandError):
    code = "last_passkey"

    def __init__(self) -> None:
        super().__init__("This is your only passkey, so it stays: add another first")


class PasskeyNotFoundError(NotFoundError):
    code = "passkey_not_found"

    def __init__(self) -> None:
        super().__init__("No such passkey")


class DeviceNotFoundError(NotFoundError):
    code = "device_not_found"

    def __init__(self) -> None:
        super().__init__("No such device")


def _model(value: object) -> object:
    """Text the browser sent: on one line, cut short rather than refused, None when nothing is left."""
    if not isinstance(value, str):
        return value
    return re.sub(r"[\s\x00-\x1f\x7f-\x9f]+", " ", value).strip()[:MODEL_MAX_LENGTH].rstrip() or None


class DeviceReport(BaseModel):
    """What the app says of the device it runs on: `model` where the browser gives it, `installed` when opened so."""

    model: Annotated[str | None, BeforeValidator(_model)] = None
    brave: bool = False
    installed: bool = False


class DeviceView(DeviceReport):
    """A signed-in device: a session, the browser it named, and whether it is the one asking."""

    id: UUID
    passkey_id: UUID
    user_agent: str | None
    created_at: datetime
    last_used_at: datetime
    current: bool


class PasskeyView(BaseModel):
    """A passkey: never its key. `multi_device`: synced by a password manager; `aaguid` names its maker."""

    id: UUID
    aaguid: UUID
    multi_device: bool
    created_at: datetime
    last_used_at: datetime | None


async def list_devices(session: AsyncSession, current: UUID | None) -> list[DeviceView]:
    rows = await session.scalars(select(SignInSession).order_by(SignInSession.last_used_at.desc(), SignInSession.id))
    return [
        DeviceView(
            id=row.id,
            passkey_id=row.passkey_id,
            user_agent=row.user_agent,
            model=row.model,
            brave=row.brave,
            installed=row.installed,
            created_at=row.created_at,
            last_used_at=row.last_used_at,
            current=row.id == current,
        )
        for row in rows
    ]


async def report_device(session: AsyncSession, current: UUID | None, report: DeviceReport) -> None:
    """Keep what the app says of its device with its session."""
    await session.execute(update(SignInSession).where(SignInSession.id == current).values(**report.model_dump()))


async def list_passkeys(session: AsyncSession) -> list[PasskeyView]:
    rows = await session.scalars(select(Passkey).order_by(Passkey.created_at, Passkey.id))
    return [PasskeyView.model_validate(row, from_attributes=True) for row in rows]


async def remove_passkey(session: AsyncSession, passkey_id: UUID) -> None:
    """Remove a passkey of the transaction's user, and with it the sessions it opened."""
    try:
        async with session.begin_nested():
            removed = await session.execute(delete(Passkey).where(Passkey.id == passkey_id).returning(Passkey.id))
            found = removed.scalar_one_or_none() is not None
    except DBAPIError as error:
        if getattr(error.orig, "sqlstate", None) == LAST_PASSKEY:
            raise LastPasskeyError from error
        raise
    if not found:
        raise PasskeyNotFoundError


async def sign_out_device(session: AsyncSession, device_id: UUID) -> None:
    """End a session of the transaction's user: its token no longer signs in, and its live stream ends."""
    removed = await session.execute(
        delete(SignInSession).where(SignInSession.id == device_id).returning(SignInSession.id)
    )
    if removed.scalar_one_or_none() is None:
        raise DeviceNotFoundError
