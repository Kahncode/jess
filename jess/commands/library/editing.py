"""
Your own change to a script in the Brain (features §17): checked, then in use, or kept apart when it doesn't pass.

What you wrote is never lost: it is in the folder, as a change by hand is, and the last version that passed goes on
running until yours does.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Self

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, CommandError, Done, Executed, NotForRunsError, execute
from jess.commands.library import changing
from jess.commands.library.decided import ScriptNotFoundError, example_script, script_row
from jess.commands.library.files import in_files, library_files
from jess.commands.library.recorded import Library, LibraryCommand, keep_aside, settle, write_files
from jess.commands.library.services import ask_for_changed
from jess.commands.refused import NotFoundError
from jess.db.fencing import fence_of
from jess.library.bench import Bench
from jess.library.checks import Described
from jess.library.tree import digest_of, is_module, script_path, test_of


class ChangedMeanwhileError(CommandError):
    """It isn't as it was when you began: nothing changed."""

    code = "changed_meanwhile"

    def __init__(self) -> None:
        super().__init__("This changed since you opened it")


class VersionNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("There is no such version of it")


@dataclass(frozen=True)
class ScriptText:
    code: str
    tests: str

    def files(self, name: str) -> dict[str, bytes]:
        path = script_path(name)
        return {path: _ended(self.code), test_of(path): _ended(self.tests)}


def _ended(text: str) -> bytes:
    """As an editor on the server would leave it: a page's field ends its lines as the browser does."""
    said = text.replace("\r\n", "\n").rstrip("\n")
    return f"{said}\n".encode()


def text_of(library: Library, name: str) -> ScriptText:
    """What the folder holds: what you see, in use or not."""
    path = script_path(name)
    held = [library.folder.get(each, library.in_use.get(each, b"")) for each in (path, test_of(path))]
    return ScriptText(*(each.decode("utf-8", "replace").replace("\0", "") for each in held))


def version_of(text: ScriptText) -> str:
    """The same for the same code and tests: what a change is made on."""
    return digest_of({"code": text.code.encode(), "tests": text.tests.encode()})


class EditScript(LibraryCommand[None]):
    """
    Your script from now on, as `save_script` checked it. With a `problem`, it is kept apart, and what is in use stays.

    Only you do, and `write_files` refuses it unless the library it makes passed its checks.
    """

    command = "library.edit"
    only_yours = True
    name: str
    # What the checks took, which may be tidier than what you wrote, and with the packages it needs
    files: dict[str, str | None]
    scripts: Mapping[str, Described] = {}
    problem: str | None = None

    async def apply(self, session: AsyncSession) -> Done[None]:
        if fence_of(session) is not None:
            raise NotForRunsError(self.command)
        row = await script_row(session, self.name)
        files = {path: None if text is None else text.encode() for path, text in self.files.items()}
        if self.problem is None:
            summary = f"Changed the script {self.name}"
            await write_files(session, files, self.scripts, summary)
        else:
            summary = f"Kept your change to the script {self.name}, which isn't in use"
            theirs = {path: content for path, content in files.items() if content is not None and is_module(path)}
            await keep_aside(session, theirs, self.problem, summary)
        return Done(summary, None, row.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        name = await example_script(session)
        text = ScriptText('"""Says hello twice."""', '"""Its tests."""')
        files: dict[str, str | None] = {path: content.decode() for path, content in text.files(name).items()}
        return cls(name=name, files=files, problem="It doesn't say hello")


async def save_script(bench: Bench, name: str, text: ScriptText, version: str) -> Executed[None]:
    """`version`: of what you began from. One that doesn't pass is kept, and not in use."""
    for _ in range(changing.TRIES):
        library = await _of(bench, name, version)
        files = text.files(name)
        if all(library.folder.get(path) == content for path, content in files.items()):
            return Executed(None, None)
        if (done := await _keep(bench, name, library, files, aside=True)) is not None:
            return done
    raise changing.LibraryBusyError


async def go_back_script(bench: Bench, name: str, commit: str, version: str) -> Executed[None]:
    """An earlier version, checked like any change. `ChecksFailedError` when it no longer passes: nothing changed."""
    for _ in range(changing.TRIES):
        library = await _of(bench, name, version)
        files = await _as_it_was(bench, library, name, commit)
        if (done := await _keep(bench, name, library, files, aside=False)) is not None:
            return done
    raise changing.LibraryBusyError


async def _as_it_was(bench: Bench, library: Library, name: str, commit: str) -> dict[str, bytes]:
    path = script_path(name)
    async with bench.record.transaction() as session:
        ours = library_files(session)
        code, tests = await in_files(
            lambda: [ours.repo.content_at(commit, ours.area, each) for each in (path, test_of(path))]
        )
    if code is None:
        raise VersionNotFoundError
    return {path: code, test_of(path): tests or library.in_use.get(test_of(path), b"")}


async def _of(bench: Bench, name: str, version: str) -> Library:
    library = await changing.look_over(bench, to_run=False)
    path = script_path(name)
    if path not in library.in_use and path not in library.folder:
        raise ScriptNotFoundError(name)
    if version_of(text_of(library, name)) != version:
        raise ChangedMeanwhileError
    return library


async def _keep(
    bench: Bench, name: str, library: Library, files: Mapping[str, bytes], *, aside: bool
) -> Executed[None] | None:
    """`aside`: keep one that doesn't pass, out of use. None: the library changed while it was checked."""
    result = await changing.checked(bench, library, files, tidy=True)
    if not result.passed and not aside:
        raise changing.ChecksFailedError(result.problems)
    made: dict[str, bytes | None] = dict(files)
    if result.passed:
        # As the checks tidied them, with the packages they need
        made = changing.differences(library, result.tree) | {path: result.tree.get(path) for path in files}
    command = EditScript(
        name=name,
        files={path: None if content is None else content.decode("utf-8", "replace") for path, content in made.items()},
        scripts=result.scripts,
        problem=None if result.passed else "\n\n".join(result.problems),
    )
    async with bench.record.transaction() as session:
        now = await settle(session)
        if (now.in_use, now.folder) != (library.in_use, library.folder):
            return None
        done = await execute(session, command, actor=Actor.YOU)
        if result.passed:
            await ask_for_changed(session, list(made))
        return done
