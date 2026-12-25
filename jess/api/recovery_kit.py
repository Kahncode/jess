"""
`/api/recovery-kit`: which version of the recovery kit is current, whether it is saved, and its check code (tech §2.8).

The kit holds the vault's master key, so it is written on the host alone (D62): Jess never has it, and no route answers
with it.
"""

from http import HTTPStatus
from typing import Any

from fastapi import APIRouter, Request

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.recovery_kit import follow_kit, saved_line
from jess.commands.secrets.refusals import SecretsUnavailableError, VaultCannotOpenError
from jess.db.pause import refuse_while_read_only
from shared.secrets_contract import CheckCode, RecoveryKit

router = APIRouter(prefix="/recovery-kit", tags=["recovery kit"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.UNPROCESSABLE_CONTENT: {"description": "Refused: `wrong_code`, not the current version's"},
    HTTPStatus.SERVICE_UNAVAILABLE: {"description": "The vault doesn't answer, or can't be opened"},
}


@router.get("")
async def get_recovery_kit(request: Request) -> RecoveryKit | None:
    """The current version, never what it holds; null while the vault doesn't answer or can't be opened."""
    client: SecretsClient = request.app.state.secrets
    try:
        return await client.recovery_kit()
    except SecretsUnavailableError, VaultCannotOpenError:
        return None


@router.post("/check", responses=_REFUSED)
async def check_code(request: Request, session: Session, body: CheckCode) -> Written[RecoveryKit]:
    """Mark the current version saved, with the code on its last line. It can't be undone: nothing to undo it with."""
    await refuse_while_read_only(session)
    client: SecretsClient = request.app.state.secrets
    # The card may not be there yet: with it, Activity always says the kit was saved
    await follow_kit(session, await client.recovery_kit())
    kit = await client.check_kit(body.check_code)
    await follow_kit(session, kit, actor=Actor.YOU)
    return Written(change_set_id=None, summary=saved_line(kit.version), value=kit)
