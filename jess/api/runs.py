"""`/api/runs`: Stop, for one chat turn or one running job (features §9, D97)."""

from http import HTTPStatus
from uuid import UUID

from fastapi import APIRouter, Request

from jess.api.dependencies import Session
from jess.chat.turns import Turns
from jess.commands.runs.stopping import StoppedRun, stop_run
from jess.commands.secrets.client import SecretsClient

router = APIRouter(prefix="/runs", tags=["runs"])


@router.post("/{run_id}/stop", responses={HTTPStatus.NOT_FOUND: {"description": "No such run"}})
async def stop(request: Request, session: Session, run_id: UUID) -> StoppedRun:
    """What the run had not done yet is refused. One that ended already says how: `status` is then not `stopped`."""
    client: SecretsClient = request.app.state.secrets
    stopped = await stop_run(session, client, run_id)
    turns: Turns = request.app.state.turns
    turns.stop_after(session, run_id)
    return stopped
