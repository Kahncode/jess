"""
The tools on the script library (tech §4.6): find a script, and read it.

`scripts_writing` writes one, and `scripts_running` runs it (`jess.commands.library`).
"""

from collections.abc import Iterable, Sequence
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.library.changing import look_over
from jess.commands.library.files import in_files, library_files
from jess.commands.library.listing import ScriptFound, list_modules, nearest, spaces_of
from jess.commands.library.recorded import Library
from jess.commands.library.services import waiting
from jess.commands.refused import NotFoundError
from jess.commands.watching.keeping import is_watch_script
from jess.db.library_models import LibraryRead
from jess.db.user import require_user
from jess.library import ruling, toolbox
from jess.library.bench import Bench
from jess.library.graph import imported, users_of
from jess.library.tree import is_test, script_path, test_of
from jess.outside.sources import Whose, declare
from jess.tools.registry import Call, Result, tool

_FOUND_AT_MOST, _PAST_VERSIONS = 20, 10


class NoSuchScriptError(NotFoundError):
    def __init__(self, names: Sequence[str]) -> None:
        super().__init__(f"There is no {', '.join(names)} in the library: scripts_find finds what there is")


class Wanting(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FindWanted(Wanting):
    # What it does, takes or gives, in a few words. Empty: all there is
    words: Annotated[str, StringConstraints(max_length=500)] = ""


class ReadWanted(Wanting):
    # Scripts by their names, or any file by its path. A tool by its name: how a script calls it, and what it gives
    names: Annotated[list[Annotated[str, StringConstraints(max_length=200)]], Field(min_length=1, max_length=10)]
    # As a past version had them, by its id in `versions`: to put one back, write it again
    version: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")] | None = None


class ModulesFound(BaseModel):
    modules: list[ScriptFound]


class FileRead(BaseModel):
    path: str
    text: str
    # What it imports of the library, and what depends on it
    uses: list[str] = []
    used_by: list[str] = []
    # The user changed it by hand: theirs isn't in use, and why
    users_edit: str | None = None
    problem: str | None = None


class Version(BaseModel):
    id: str
    at: str
    summary: str


class FilesRead(BaseModel):
    files: list[FileRead]
    versions: list[Version] = []


for each in (ScriptFound, FileRead, Version):
    declare(each, Whose.YOURS)


@tool(
    "scripts_find",
    "Find a script or a shared function you already have: by what it does, takes or gives. Look before you write one.",
    FindWanted,
    answers=ModulesFound,
)
async def find(call: Call, wanted: FindWanted) -> Result:
    library = await look_over(Bench.of(call.held), to_run=False)
    async with call.transaction() as session:
        modules = await modules_for(session, call, library)
    found = nearest(modules, wanted.words, _FOUND_AT_MOST) if wanted.words.strip() else modules
    return Result(f"Found {len(found)}", ModulesFound(modules=found))


@tool(
    "scripts_read",
    "Read scripts or shared modules whole, with their tests, by name or path. Read one before you change it.",
    ReadWanted,
    answers=FilesRead,
)
async def read(call: Call, wanted: ReadWanted) -> Result:
    library = await look_over(Bench.of(call.held), to_run=False)
    known = library.in_use.keys() | library.folder.keys()
    tools = [FileRead(path=toolbox.PATH, text=text) for each in wanted.names if (text := toolbox.function_of(each))]
    contracts = {each.path: each for each in ruling.CONTRACTS}
    tools += [FileRead(path=at, text=contracts[at].content().decode()) for at in wanted.names if at in contracts]
    wanted_files = [each for each in wanted.names if each not in contracts and not toolbox.function_of(each)]
    named = [each if "/" in each else script_path(each) for each in wanted_files]
    if not named:
        return Result(f"Read {len(tools)} of Jess's own", FilesRead(files=tools))
    if theirs := [each for each in named if is_watch_script(each)]:
        # They hold words of what they watch, which would pass for Jess's own
        raise NoSuchScriptError(theirs)
    if wanted.version is None and (missing := [each for each in named if each not in known]):
        raise NoSuchScriptError(missing)
    paths = list(dict.fromkeys(each for path in named for each in (path, *_tests_beside(path, known))))
    async with call.transaction() as session:
        if wanted.version is not None:
            return Result("Read a past version", await _as_it_was(session, wanted.version, paths))
        await note_read(session, call, library, paths)
        files = library_files(session)
        past = await in_files(lambda: files.repo.history(files.area, paths[0], _PAST_VERSIONS))
    versions = [Version(id=each.id, at=each.at.isoformat(), summary=each.summary) for each in past]
    return Result(
        f"Read {len(paths)} files",
        FilesRead(files=[*tools, *(shown(library, each) for each in paths)], versions=versions),
    )


def _tests_beside(path: str, known: Iterable[str]) -> list[str]:
    return [test_of(path)] if not is_test(path) and test_of(path) in known else []


async def _as_it_was(session: AsyncSession, version: str, paths: Sequence[str]) -> FilesRead:
    files = library_files(session)
    held = {path: await in_files(lambda path=path: files.repo.content_at(version, files.area, path)) for path in paths}
    there = {path: content for path, content in held.items() if content is not None}
    if not there:
        raise NoSuchScriptError(paths)
    return FilesRead(files=[FileRead(path=path, text=_text(content)) for path, content in there.items()])


def shown(library: Library, path: str) -> FileRead:
    content, edit = library.in_use.get(path), library.folder.get(path)
    if content is None:
        # Written by hand, and never passed
        return FileRead(path=path, text=_text(edit or b""), problem=library.problems.get(path))
    return FileRead(
        path=path,
        text=_text(content),
        uses=sorted(imported(path, library.in_use)),
        used_by=sorted(users_of([path], library.in_use) - {path}),
        users_edit=None if edit is None or edit == content else _text(edit),
        problem=library.problems.get(path),
    )


def _text(content: bytes) -> str:
    return content.decode("utf-8", "replace").replace("\0", "")


async def modules_for(session: AsyncSession, call: Call, library: Library) -> list[ScriptFound]:
    spaces = await spaces_of(session, item_id=call.held.item_id, chat_id=call.held.about_chat_id)
    waits = await waiting(session, library.in_use)
    found = await list_modules(session, library.in_use, spaces)
    return [
        each.model_copy(update={"waits_for": waits.get(each.name or "", [])})
        for each in found
        if not is_watch_script(each.path)
    ]


async def note_read(session: AsyncSession, call: Call, library: Library, paths: Iterable[str]) -> None:
    shared = {"run_id": call.held.id, "user_id": await require_user(session)}
    seen = {path: library.seen(path) for path in paths}
    rows = [
        {**shared, "path": path, "version": each[0], "in_folder": each[1]} for path, each in seen.items() if each[0]
    ]
    if rows:
        new = insert(LibraryRead).values(rows)
        now = {"version": new.excluded.version, "in_folder": new.excluded.in_folder}
        await session.execute(new.on_conflict_do_update(index_elements=["run_id", "path"], set_=now))
