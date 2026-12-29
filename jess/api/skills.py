"""
`/api/library/skills`: the skills in use (tech §4.6), and pinning one.

Each says when it is used, and whether it is parked, failing or pinned. Changes that wait are in `/api/library/drafts`.
"""

from datetime import UTC, datetime
from http import HTTPStatus

from fastapi import APIRouter
from pydantic import BaseModel

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.skills.listing import SkillFound, list_skills
from jess.commands.skills.recorded import settle
from jess.commands.skills.writing import PinSkill

router = APIRouter(prefix="/library/skills", tags=["library"])


class Pinned(BaseModel):
    pinned: bool


@router.get("")
async def get_skills(session: Session) -> list[SkillFound]:
    """By name, those parked too."""
    return await list_skills(session, await settle(session), None, datetime.now(UTC))


@router.put("/{name}/pinned", responses={HTTPStatus.NOT_FOUND: {"description": "No such skill"}})
async def pin(session: Session, name: str, body: Pinned) -> Written[None]:
    """A pinned one is never parked."""
    return Written.of(await execute(session, PinSkill(name=name, pinned=body.pinned), actor=Actor.YOU))
