"""
`/api/library/skills`: the skills (tech §4.6), each one's page in the Brain, and what you change and decide of one.

Your change that can't be used is kept, and the page says so (`edit`). Changes that wait are in `/api/library/drafts`.
"""

from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor, Command, execute
from jess.commands.skills.deciding import BringBackSkill, LimitSkill, LockSkill
from jess.commands.skills.editing import Commit, EditSkill, GoBackSkill
from jess.commands.skills.listing import SkillFound, list_skills
from jess.commands.skills.pages import SkillPage, skill_page
from jess.commands.skills.recorded import settle
from jess.commands.skills.text import SkillText
from jess.commands.skills.writing import PinSkill

router = APIRouter(prefix="/library/skills", tags=["library"])
_NOT_FOUND: dict[int | str, dict[str, Any]] = {HTTPStatus.NOT_FOUND: {"description": "No such skill"}}
_CHANGED = _NOT_FOUND | {HTTPStatus.CONFLICT: {"description": "It changed since: `changed_meanwhile`"}}


class Pinned(BaseModel):
    pinned: bool


class Locked(BaseModel):
    locked: bool


class ForSpace(BaseModel):
    # None: every space
    space_id: UUID | None


class SaveSkill(SkillText):
    model_config = ConfigDict(extra="forbid")
    # The page's, as it was when you began
    version: str


class GoBackTo(BaseModel):
    # One of the page's `versions`
    id: Commit


async def _done(session: Session, name: str, command: Command[None]) -> Written[SkillPage]:
    done = Written.of(await execute(session, command, actor=Actor.YOU))
    return done.showing(await skill_page(session, name, datetime.now(UTC)))


@router.get("")
async def get_skills(session: Session) -> list[SkillFound]:
    """By name, those parked too."""
    return await list_skills(session, await settle(session), None, datetime.now(UTC))


@router.get("/{name}", responses=_NOT_FOUND)
async def get_skill(session: Session, name: str) -> SkillPage:
    return await skill_page(session, name, datetime.now(UTC))


@router.put("/{name}", responses=_CHANGED)
async def save(session: Session, name: str, body: SaveSkill) -> Written[SkillPage]:
    """In use at once. One that can't be a skill is kept as `edit`, and the version before goes on being used."""
    text = SkillText(description=body.description, body=body.body)
    return await _done(session, name, EditSkill(name=name, text=text, version=body.version))


@router.post(
    "/{name}/go-back",
    responses=_NOT_FOUND | {HTTPStatus.UNPROCESSABLE_CONTENT: {"description": "It can't be used now: `bad_skill`"}},
)
async def go_back(session: Session, name: str, to: GoBackTo) -> Written[SkillPage]:
    return await _done(session, name, GoBackSkill(name=name, commit=to.id))


@router.put("/{name}/pinned", responses=_NOT_FOUND)
async def pin(session: Session, name: str, body: Pinned) -> Written[SkillPage]:
    """A pinned one is never parked, and the weekly upkeep leaves it alone."""
    return await _done(session, name, PinSkill(name=name, pinned=body.pinned))


@router.put("/{name}/locked", responses=_NOT_FOUND)
async def lock(session: Session, name: str, body: Locked) -> Written[SkillPage]:
    """A locked one is changed by you alone."""
    return await _done(session, name, LockSkill(name=name, locked=body.locked))


@router.put(
    "/{name}/space",
    responses=_NOT_FOUND | {HTTPStatus.CONFLICT: {"description": "Your own change isn't in use yet: `edit_waits`"}},
)
async def limit(session: Session, name: str, body: ForSpace) -> Written[SkillPage]:
    return await _done(session, name, LimitSkill(name=name, space_id=body.space_id))


@router.post("/{name}/bring-back", responses=_NOT_FOUND)
async def bring_back(session: Session, name: str) -> Written[SkillPage]:
    """Out of those parked, for 90 days at least."""
    return await _done(session, name, BringBackSkill(name=name))
