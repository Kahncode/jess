"""
`/api/trust`: what Jess can do through each connection, and what you let it do alone (features §9, tech §2.6).

The list is what code registered (`jess.commands.effects.actions.EFFECTS`), so an action a connection gains later is there
by itself, and asks.
"""

from http import HTTPStatus
from typing import Any
from uuid import UUID

from fastapi import APIRouter

from jess.api.dependencies import Session
from jess.api.items import run
from jess.api.written import Written
from jess.commands.effects.trust import (
    ConnectionActions,
    RemoveTrustRule,
    SetTrustRule,
    TrustRuleView,
    list_actions,
)

router = APIRouter(prefix="/trust", tags=["trust"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such action, space or rule"},
    HTTPStatus.CONFLICT: {"description": "Refused: `above_ceiling`, beyond what this action may ever be allowed"},
}


@router.get("")
async def get_actions(session: Session) -> list[ConnectionActions]:
    return await list_actions(session)


@router.put("/rules", responses=_REFUSED)
async def set_rule(session: Session, body: SetTrustRule) -> Written[TrustRuleView]:
    """Add the rule, or change the level of the one there is for this action, space and recipient."""
    return await run(session, body)


@router.delete("/rules/{rule_id}", responses=_REFUSED)
async def remove_rule(session: Session, rule_id: UUID) -> Written[None]:
    """Jess asks again for what it allowed."""
    return await run(session, RemoveTrustRule(rule_id=rule_id))
