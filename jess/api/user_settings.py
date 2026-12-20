"""`/api/settings`: the user's settings, read with their defaults, and changed by giving only what changes."""

from fastapi import APIRouter

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.settings import ChangeSettings, ReportDevice, SettingsView, read_settings

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("")
async def get_settings(session: Session) -> SettingsView:
    return await read_settings(session)


@router.patch("")
async def change_settings(session: Session, body: ChangeSettings) -> Written[SettingsView]:
    done = await execute(session, body, actor=Actor.YOU)
    return Written.of(done)


@router.put("/device")
async def report_device(session: Session, body: ReportDevice) -> Written[SettingsView]:
    """The app's language and time zone, as the device has them: recorded only when they change."""
    done = await execute(session, body, actor=Actor.SYSTEM)
    return Written.of(done)
