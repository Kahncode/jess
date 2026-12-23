"""`/api/routines`: the routines and their last runs, for the Automations screen. Its actions come with the screen."""

from fastapi import APIRouter

from jess.api.dependencies import Session
from jess.commands.runs.read import RoutineView, read_routines

router = APIRouter(prefix="/routines", tags=["routines"])


@router.get("")
async def get_routines(session: Session) -> list[RoutineView]:
    """Every routine, on or not yet, with its next time and its last runs, the latest first."""
    return await read_routines(session)
