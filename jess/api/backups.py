"""`/api/backups`: the latest backups, for Settings, Backups (setup-backups.js)."""

from fastapi import APIRouter, Request

from jess.api.dependencies import Session
from jess.commands.backups.read import BackupsView, read_backups
from jess.settings import JessSettings

router = APIRouter(prefix="/backups", tags=["backups"])


@router.get("")
async def get_backups(request: Request, session: Session) -> BackupsView:
    settings: JessSettings = request.app.state.settings
    return await read_backups(session, settings.backups)
