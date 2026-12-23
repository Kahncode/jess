"""
`/api/backups`: the latest backups, your bucket and the outside heartbeat, for Settings, Backups (tech §2.8, §1.15).

And the secure fields of the two setups.
"""

from http import HTTPStatus
from typing import Any

from fastapi import APIRouter, Request

from jess.api.dependencies import Session
from jess.api.secrets import SecureField
from jess.commands.backups import heartbeat, off_site
from jess.commands.backups.read import BackupsView, read_backups
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.reconnect import lost_secret
from jess.db.user import require_user
from jess.settings import JessSettings

router = APIRouter(prefix="/backups", tags=["backups"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.SERVICE_UNAVAILABLE: {"description": "The vault doesn't answer, or can't be opened"},
}


@router.get("")
async def get_backups(request: Request, session: Session) -> BackupsView:
    settings: JessSettings = request.app.state.settings
    return await read_backups(session, settings.backups, request.app.state.secrets)


@router.post("/bucket/fields", responses=_REFUSED)
async def open_bucket_field(request: Request, session: Session) -> SecureField:
    """
    Open a secure field for the backup bucket: its address, name, key ID and key, as one JSON value (`Bucket`).

    It is tested before it is saved, in place of the one there was: a bucket that fails answers `bucket_refused`, with
    the `test`. One the vault lost comes back this way.
    """
    client: SecretsClient = request.app.state.secrets
    lost = await lost_secret(session, off_site.CONNECTION)
    return SecureField.of(await client.open_bucket_field(await require_user(session), lost))


@router.post("/heartbeat/fields", responses=_REFUSED)
async def open_heartbeat_field(request: Request, session: Session) -> SecureField:
    """
    Open a secure field for the heartbeat's two ping addresses, as one JSON value (`Heartbeat`).

    Each gets a test ping before they are saved, in place of those there were: one that doesn't arrive answers
    `heartbeat_refused`, with the `test`. Those the vault lost come back this way.
    """
    client: SecretsClient = request.app.state.secrets
    lost = await lost_secret(session, heartbeat.CONNECTION)
    return SecureField.of(await client.open_heartbeat_field(await require_user(session), lost))
