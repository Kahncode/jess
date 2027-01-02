"""A script as its page in the Brain shows it (features §17), and the list of them. Nothing is checked or run for it."""

import ast
from datetime import datetime
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.library.decided import ScriptNotFoundError, script_row
from jess.commands.library.drafts import DraftKind
from jess.commands.library.editing import text_of, version_of
from jess.commands.library.files import in_files, library_files
from jess.commands.library.listing import ran_of
from jess.commands.library.own_changes import LastChange, last_own_change
from jess.commands.library.recorded import Library, settle
from jess.commands.library.services import waiting_for
from jess.commands.library.used_by import (
    RoutineNamed,
    routines_named,
    routines_of_scripts,
    rules_of,
    skills_calling,
)
from jess.commands.library.views import PageDecided, PageVersion
from jess.db.library_models import LibraryCheck, LibraryFile
from jess.library.graph import parsed, users_of
from jess.library.tree import is_script, script_name, script_path, test_of

_PAST_VERSIONS = 20


class ScriptListed(BaseModel):
    name: str
    # Empty: it was added by hand and never passed its checks
    description: str
    in_use: bool
    # What it is given, as JSON Schema. None: none ever passed its checks
    takes: dict[str, Any] | None


class ScriptEdit(BaseModel):
    """Your change that isn't in use."""

    code: str
    tests: str
    # What the checks said, as they said it: for whoever reads the code. None: they haven't run on it yet
    problem: str | None


class ScriptPage(PageDecided):
    name: str
    description: str
    # None: none ever passed its checks
    code: str | None
    tests: str | None
    # What a change is made on
    version: str
    edit: ScriptEdit | None
    # It asks a model for a decision
    asks_model: bool
    ran: int
    failed: int
    # How many tests it has, and when all of them last passed, on the library as it is now
    tests_count: int
    checked_at: datetime | None
    # It isn't in use until you allow these services
    waits_for: list[str]
    routines: list[RoutineNamed]
    # Written on it
    scripts: list[str]
    skills: list[str]
    # Your planning rules it says, in your words
    rules: list[str]
    versions: list[PageVersion]
    # The last change Jess made to it by itself
    last_change: LastChange | None


async def list_scripts(session: AsyncSession) -> list[ScriptListed]:
    await settle(session)
    rows = (await session.execute(select(LibraryFile).order_by(LibraryFile.path))).scalars()
    return [
        ScriptListed(
            name=script_name(row.path),
            description=row.description or "",
            in_use=row.in_use is not None,
            takes=row.takes,
        )
        for row in rows
        if is_script(row.path)
    ]


async def script_page(session: AsyncSession, name: str) -> ScriptPage:
    library, path = await settle(session), script_path(name)
    if path not in library.in_use and path not in library.folder:
        raise ScriptNotFoundError(name)
    row, tests = await script_row(session, name), library.in_use.get(test_of(path))
    code, did, shown = library.in_use.get(path), await ran_of(session, name), text_of(library, name)
    files = library_files(session)
    past = await in_files(lambda: files.repo.history(files.area, path, _PAST_VERSIONS))
    using = users_of([path], library.in_use) - {path} if code is not None else ()
    return ScriptPage(
        name=name,
        description=row.description or "",
        code=None if code is None else _text(code),
        tests=None if tests is None else _text(tests),
        version=version_of(shown),
        edit=_edit(library, name),
        asks_model=code is not None and _asks_model(code),
        ran=did.ran,
        failed=did.failed,
        tests_count=_tests_in(tests or b""),
        checked_at=await _passed_at(session, library.digest),
        waits_for=[] if code is None else await waiting_for(session, library.in_use, name),
        routines=await routines_named(session, (await routines_of_scripts(session)).get(name, ())),
        scripts=sorted(script_name(each) for each in using if is_script(each)),
        skills=await skills_calling(session, name),
        rules=await rules_of(session, name),
        versions=[PageVersion(id=each.id, at=each.at, summary=each.summary) for each in past],
        last_change=await last_own_change(session, DraftKind.SCRIPT, name),
        space_id=row.space_id,
        pinned=row.pinned,
        locked=row.locked,
    )


def _edit(library: Library, name: str) -> ScriptEdit | None:
    paths = [script_path(name), test_of(script_path(name))]
    if not any(path in library.edits or path in library.problems for path in paths):
        return None
    now = text_of(library, name)
    problem = next((library.problems[path] for path in paths if path in library.problems), None)
    return ScriptEdit(code=now.code, tests=now.tests, problem=problem)


def _text(content: bytes) -> str:
    return content.decode("utf-8", "replace").replace("\0", "")


async def _passed_at(session: AsyncSession, digest: str) -> datetime | None:
    query = select(LibraryCheck.created_at).where(LibraryCheck.digest == digest, LibraryCheck.passed)
    return (await session.execute(query)).scalar_one_or_none()


def _asks_model(code: bytes) -> bool:
    module = parsed(code)
    each = ast.walk(module) if module is not None else ()
    return any(
        isinstance(node, ast.Call)
        and (getattr(node.func, "id", None) == "decide" or getattr(node.func, "attr", None) == "decide")
        for node in each
    )


def _tests_in(tests: bytes) -> int:
    module = parsed(tests)
    each = ast.walk(module) if module is not None else ()
    return sum(
        isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith("test") for node in each
    )
