"""`/api/updates`: the Updates page (setup-updates.js). The mode is a setting, changed through `/api/settings`."""

from fastapi import APIRouter, Request

from jess.api.dependencies import Session
from jess.commands.updates.read import UpdatesView, read_updates
from jess.settings import JessSettings

router = APIRouter(prefix="/updates", tags=["updates"])


@router.get("")
async def get_updates(request: Request, session: Session) -> UpdatesView:
    settings: JessSettings = request.app.state.settings
    return await read_updates(session, settings.app_version)
