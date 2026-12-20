"""`/api/settings`: the user's settings, read with their defaults, and changed by giving only what changes."""

from fastapi import APIRouter

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.settings import ChangeSettings, SettingsView, read_settings

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("")
async def get_settings(session: Session) -> SettingsView:
    return await read_settings(session)


@router.patch("")
async def change_settings(session: Session, body: ChangeSettings) -> Written[SettingsView]:
    done = await execute(session, body, actor=Actor.YOU)
    return Written(change_set_id=done.change_set_id, value=done.value)
