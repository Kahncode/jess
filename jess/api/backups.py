"""
`/api/backups`: the backups, for the app (tech §2.8).

The latest ones and your bucket, for Settings, Backups; the bucket's secure field; and Change it, on the card that
proposes deleting old ones.
"""

from http import HTTPStatus
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel

from jess.api.dependencies import Session
from jess.api.secrets import SecureField
from jess.api.written import Written
from jess.commands.backups.cleanup import Months
from jess.commands.backups.off_site import CONNECTION
from jess.commands.backups.read import BackupsView, read_backups
from jess.commands.backups.size_watch import keep_months
from jess.commands.decisions.answering import Version
from jess.commands.decisions.views import DecisionView
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.reconnect import lost_secret
from jess.db.user import require_user
from jess.settings import JessSettings

router = APIRouter(prefix="/backups", tags=["backups"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.SERVICE_UNAVAILABLE: {"description": "The vault doesn't answer, or can't be opened"},
}


class KeepIn(BaseModel):
    # The version of the card changed
    version: Version
    months: Months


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
    lost = await lost_secret(session, CONNECTION)
    return SecureField.of(await client.open_bucket_field(await require_user(session), lost))


@router.post(
    "/cleanup/{decision_id}/keep",
    responses=_REFUSED
    | {HTTPStatus.CONFLICT: {"description": "Refused: `stale_decision` as an answer is, or `nothing_to_delete`"}},
)
async def keep(request: Request, session: Session, decision_id: UUID, body: KeepIn) -> Written[DecisionView | None]:
    """Change it: the card asks again, to keep the last `months`. It deletes nothing."""
    client: SecretsClient = request.app.state.secrets
    return Written.of(await keep_months(session, client, decision_id, body.version, body.months))
