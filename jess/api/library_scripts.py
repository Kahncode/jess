"""
`/api/library/scripts`: the scripts (tech §4.6), each one's page in the Brain, and what you change and decide of one.

Saving one answers once its checks ran. One that doesn't pass is kept as the page's `edit`, and the last version that
passed goes on running. 503 when no program can be run now: nothing was saved.
"""

from http import HTTPStatus
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict

from jess.api.dependencies import Session
from jess.api.guard import USER_STATE
from jess.api.skills import ForSpace, GoBackTo, Locked, Pinned
from jess.api.written import Written
from jess.commands import Actor, Command, Executed, execute
from jess.commands.library.decided import LimitScript, LockScript, PinScript
from jess.commands.library.drafts import Content
from jess.commands.library.editing import ScriptText, go_back_script, save_script
from jess.commands.library.pages import ScriptListed, ScriptPage, list_scripts, script_page
from jess.jobs import Work
from jess.library.bench import Bench

router = APIRouter(prefix="/library/scripts", tags=["library"])
_NOT_FOUND: dict[int | str, dict[str, Any]] = {HTTPStatus.NOT_FOUND: {"description": "No such script"}}
_CHANGED = _NOT_FOUND | {
    HTTPStatus.CONFLICT: {"description": "It changed since: `changed_meanwhile`"},
    HTTPStatus.SERVICE_UNAVAILABLE: {"description": "No program can be run now"},
}


class SaveScript(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Content
    tests: Content
    # The page's, as it was when you began
    version: str


class GoBackScript(GoBackTo):
    version: str


def _bench(request: Request) -> Bench:
    """The checks run in transactions of their own: the request's would hold the library locked meanwhile."""
    state = request.app.state
    # It answers you, so it goes before background work
    return Bench(Work(state.database, getattr(request.state, USER_STATE)), state.secrets, for_chat=True)


async def _checked(bench: Bench, name: str, done: Executed[None]) -> Written[ScriptPage]:
    async with bench.record.transaction() as session:
        return Written.of(done).showing(await script_page(session, name))


async def _done(session: Session, name: str, command: Command[None]) -> Written[ScriptPage]:
    done = Written.of(await execute(session, command, actor=Actor.YOU))
    return done.showing(await script_page(session, name))


@router.get("")
async def get_scripts(session: Session) -> list[ScriptListed]:
    """By name, those you added by hand that aren't in use too."""
    return await list_scripts(session)


@router.get("/{name}", responses=_NOT_FOUND)
async def get_script(session: Session, name: str) -> ScriptPage:
    return await script_page(session, name)


@router.put("/{name}", responses=_CHANGED)
async def save(request: Request, name: str, body: SaveScript) -> Written[ScriptPage]:
    bench = _bench(request)
    done = await save_script(bench, name, ScriptText(body.code, body.tests), body.version)
    return await _checked(bench, name, done)


@router.post(
    "/{name}/go-back",
    responses=_CHANGED | {HTTPStatus.UNPROCESSABLE_CONTENT: {"description": "It no longer passes: `checks_failed`"}},
)
async def go_back(request: Request, name: str, to: GoBackScript) -> Written[ScriptPage]:
    """Checked like any change, and nothing changed when it no longer passes."""
    bench = _bench(request)
    return await _checked(bench, name, await go_back_script(bench, name, to.id, to.version))


@router.put("/{name}/pinned", responses=_NOT_FOUND)
async def pin(session: Session, name: str, body: Pinned) -> Written[ScriptPage]:
    """A pinned one is always among those every conversation starts with, and the weekly upkeep leaves it alone."""
    return await _done(session, name, PinScript(name=name, pinned=body.pinned))


@router.put("/{name}/locked", responses=_NOT_FOUND)
async def lock(session: Session, name: str, body: Locked) -> Written[ScriptPage]:
    """A locked one is changed by you alone."""
    return await _done(session, name, LockScript(name=name, locked=body.locked))


@router.put("/{name}/space", responses=_NOT_FOUND)
async def limit(session: Session, name: str, body: ForSpace) -> Written[ScriptPage]:
    return await _done(session, name, LimitScript(name=name, space_id=body.space_id))
