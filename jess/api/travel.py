"""`/api/travel-rules`: how you get around (tech §3.7), read with its defaults, and changed by giving only what changes."""

from fastapi import APIRouter

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.travel.rules import ChangeTravelRules, TravelRules, read_travel_rules

router = APIRouter(prefix="/travel-rules", tags=["scheduling"])


@router.get("")
async def get_travel_rules(session: Session) -> TravelRules:
    return await read_travel_rules(session)


@router.patch("")
async def change_travel_rules(session: Session, body: ChangeTravelRules) -> Written[TravelRules]:
    done = await execute(session, body, actor=Actor.YOU)
    return Written.of(done)
