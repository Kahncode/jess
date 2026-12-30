"""
`/api/library/skills`: the skills in use (tech §4.6), and pinning or locking one.

Each says when it is used, and whether it is parked, failing, pinned or locked. Changes that wait are in `/api/library/drafts`.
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
from jess.commands.skills.writing import LockSkill, PinSkill

router = APIRouter(prefix="/library/skills", tags=["library"])


class Pinned(BaseModel):
    pinned: bool


class Locked(BaseModel):
    locked: bool


@router.get("")
async def get_skills(session: Session) -> list[SkillFound]:
    """By name, those parked too."""
    return await list_skills(session, await settle(session), None, datetime.now(UTC))


@router.put("/{name}/pinned", responses={HTTPStatus.NOT_FOUND: {"description": "No such skill"}})
async def pin(session: Session, name: str, body: Pinned) -> Written[None]:
    """A pinned one is never parked, and the weekly upkeep leaves it alone."""
    return Written.of(await execute(session, PinSkill(name=name, pinned=body.pinned), actor=Actor.YOU))


@router.put("/{name}/locked", responses={HTTPStatus.NOT_FOUND: {"description": "No such skill"}})
async def lock(session: Session, name: str, body: Locked) -> Written[None]:
    """A locked one is changed by you alone."""
    return Written.of(await execute(session, LockSkill(name=name, locked=body.locked), actor=Actor.YOU))
