"""
Changing the library, with its checks (tech §4.6): in the sandbox, with no transaction open meanwhile.

- `look_over`: the library to work with. What you changed by hand is checked first, and used once it passes.
- `checked`: what a change would make, with the packages it needs, checked. `keep`: the same, kept once it passed.

The commands themselves refuse what no check passed (`recorded.write_files`), whoever calls them.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Self
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.in_runs import run_at_work
from jess.commands.layer import Actor, ChangeSetRow, Done, execute, recording
from jess.commands.library.installing import installed, vet, with_packages
from jess.commands.library.published import PackageRefusedError
from jess.commands.library.recorded import (
    Library,
    LibraryCommand,
    has_passed,
    note_problem,
    record_check,
    settle,
    write_files,
)
from jess.commands.refused import CommandError
from jess.jobs import Work
from jess.library.bench import Bench
from jess.library.checks import Checked, Described, check
from jess.library.described import misshapen
from jess.library.tree import LOCK, PROJECT, Tree, digest_of, is_test, test_of

# How often a change is made again on what someone else changed while it was checked
TRIES = 3
_SETTINGS = (PROJECT, LOCK)


class ChecksFailedError(CommandError):
    """It didn't pass: nothing changed, and what was in use still is."""

    status = 422
    code = "checks_failed"

    def __init__(self, problems: Sequence[str]) -> None:
        super().__init__("It didn't pass its checks, so nothing changed")
        self.problems = list(problems)

    def details(self) -> dict[str, Any]:
        return {"problems": self.problems}


class LibraryBusyError(CommandError):
    code = "library_changed"

    def __init__(self) -> None:
        super().__init__("The library changed while this was checked: try again")


class ClaimedChangeError(CommandError):
    """It comes from a run that read someone else's words: it can only wait for you."""

    status = 403
    code = "needs_yes"

    def __init__(self) -> None:
        super().__init__("After reading someone else's words, a change to a script waits for the user")


class KeepFiles(LibraryCommand[list[str]]):
    """Use these files from now on: None is one that goes. The library they make has passed its checks, or it is refused."""

    command = "library.keep"
    files: dict[str, str | None]
    scripts: Mapping[str, Described] = {}
    summary: str
    space_id: UUID | None = None

    async def apply(self, session: AsyncSession) -> Done[list[str]]:
        run = await run_at_work(session)
        if run is not None and run.tainted:
            raise ClaimedChangeError
        files = {path: None if text is None else text.encode() for path, text in self.files.items()}
        await write_files(session, files, self.scripts, self.summary, space_id=self.space_id)
        return Done(f"Changed the scripts: {self.summary}", sorted(files), self.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        path = "library/shared/examples.py"
        files: dict[str, str | None] = {path: '"""An example."""\n', test_of(path): '"""Its tests."""\n'}
        library = await settle(session)
        made = library.with_files({name: (text or "").encode() for name, text in files.items()})
        await record_check(session, digest_of(made), passed=True)
        return cls(files=files, summary="add an example")


@dataclass(frozen=True)
class Wanted:
    """A change to keep: None is a file that goes."""

    files: Mapping[str, bytes | None]
    summary: str
    space_id: UUID | None = None


async def checked(bench: Bench, library: Library, files: Mapping[str, bytes | None], *, tidy: bool = False) -> Checked:
    """The library with these files, checked: what it needs of the package index is installed first."""
    tree: Tree = library.with_files(files)
    if problems := misshapen(tree):
        return Checked(tree, tuple(problems))
    try:
        asked, tree = tree, await with_packages(bench, tree)
        if tree is asked and any(tree.get(each) != library.in_use.get(each) for each in _SETTINGS):
            # Your own, which nothing looked up yet
            await vet(bench, tree)
        packages = await installed(bench, tree)
    except PackageRefusedError as error:
        return Checked(tree, (str(error),))
    # On one that never passed as a whole, everything is checked again
    sound = await _is_sound(bench, library)
    result = await check(
        bench, tree, differences(library, tree) if sound else tree.keys(), packages, tidy=tidy and sound
    )
    async with bench.record.transaction() as session:
        await record_check(session, digest_of(result.tree), passed=result.passed)
    return result


def differences(library: Library, tree: Tree) -> dict[str, bytes | None]:
    """What makes this tree of the one in use."""
    paths = sorted(tree.keys() | library.in_use.keys())
    return {path: tree.get(path) for path in paths if tree.get(path) != library.in_use.get(path)}


async def keep(bench: Bench, work: Work, wanted: Wanted, library: Library) -> tuple[Library, Checked]:
    """
    Check the change on the library as it is, and keep it. `ChecksFailedError` when it doesn't pass.

    `work`: the transactions it is written in, a run's own when it is one's. `library`: as `look_over` gave it.
    """
    for _ in range(TRIES):
        result = await checked(bench, library, wanted.files, tidy=True)
        if not result.passed:
            raise ChecksFailedError(result.problems)
        files = differences(library, result.tree)
        if not files:
            return library, result
        said = {path: None if content is None else content.decode() for path, content in files.items()}
        command = KeepFiles(files=said, scripts=dict(result.scripts), summary=wanted.summary, space_id=wanted.space_id)
        async with work.transaction() as session:
            now = await settle(session)
            if now.in_use == library.in_use:
                await execute(session, command, actor=Actor.JESS)
                return await settle(session), result
        library = await look_over(bench, to_run=False)
    raise LibraryBusyError


async def look_over(bench: Bench, *, to_run: bool = True) -> Library:
    """
    The library in use, once your changes by hand were checked. Those that don't pass are kept, with why.

    `to_run`: `ChecksFailedError` when what is in use never passed as a whole, as after an undo of one change among
    several. Nothing of it runs until it does; a change may still mend it.
    """
    async with bench.record.transaction() as session:
        library = await settle(session)
    if library.edits:
        library = await _take_in(bench, library)
    if to_run and not await _is_sound(bench, library):
        result = await checked(bench, library, {})
        if not result.passed:
            raise ChecksFailedError(result.problems)
    return library


async def _is_sound(bench: Bench, library: Library) -> bool:
    async with bench.record.transaction() as session:
        return await has_passed(session, library.digest)


async def _take_in(bench: Bench, library: Library) -> Library:
    """All your changes together, or, should they not pass, each by itself."""
    if await _took(bench, library, library.edits) is None:
        return await _settled(bench)
    for unit in _units(library.edits) if len(_units(library.edits)) > 1 else [library.edits]:
        now = await _settled(bench)
        edits = {path: now.edits[path] for path in unit if path in now.edits}
        if edits and (problem := await _took(bench, now, edits)) is not None:
            async with bench.record.transaction() as session:
                if (await settle(session)).edits.items() >= edits.items():
                    await note_problem(session, sorted(edits), problem)
    return await _settled(bench)


async def _settled(bench: Bench) -> Library:
    async with bench.record.transaction() as session:
        return await settle(session)


async def _took(bench: Bench, library: Library, edits: Mapping[str, bytes | None]) -> str | None:
    """None: they passed, and are used. Otherwise why not."""
    result = await checked(bench, library, edits)
    if not result.passed:
        return "\n\n".join(result.problems)
    async with bench.record.transaction() as session:
        now = await settle(session)
        if now.in_use == library.in_use and now.edits.items() >= edits.items():
            row = ChangeSetRow(Actor.YOU, f"In use, as you changed them: {', '.join(sorted(edits))}", of_run=False)
            async with recording(session, row):
                files = differences(library, result.tree) | dict(edits)
                await write_files(session, files, result.scripts, "use what was changed by hand")
    return None


def _units(edits: Mapping[str, bytes | None]) -> list[dict[str, bytes | None]]:
    """What is checked by itself: a module with its tests, and the project's settings."""
    named: dict[str, dict[str, bytes | None]] = {}
    for path, content in edits.items():
        name = PROJECT if path in _SETTINGS else path if is_test(path) or not path.endswith(".py") else test_of(path)
        named.setdefault(name, {})[path] = content
    return list(named.values())
