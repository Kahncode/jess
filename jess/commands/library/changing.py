"""
Changing the library, with its checks (tech §4.6): in the sandbox, with no transaction open meanwhile.

- `look_over`: the library to work with. What you changed by hand is checked first, and used once it passes.
- `checked`: what a change would make, with the packages it needs, checked. `keep`: the same, kept once it passed.

The commands themselves refuse what no check passed (`recorded.write_files`), whoever calls them.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Self
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.in_runs import run_at_work
from jess.commands.layer import Actor, ChangeSetRow, Done, execute, recording
from jess.commands.library.decided import limit, not_limited, refuse_locked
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
from jess.library.tree import LOCK, PROJECT, Tree, digest_of, test_of, units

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


class ReadFirstError(CommandError):
    """It would write over what the run hasn't seen."""

    code = "read_first"

    def __init__(self, paths: Sequence[str]) -> None:
        super().__init__("Read these with scripts_read first, as they are now, then write them again")
        self.paths = list(paths)

    def details(self) -> dict[str, list[str]]:
        return {"paths": self.paths}


class ChangedByHandError(CommandError):
    """It would write over the user's own change to the project's settings, which isn't in use."""

    code = "changed_by_hand"

    def __init__(self, paths: Sequence[str]) -> None:
        super().__init__(
            f"The user changed {', '.join(paths)} by hand, and that didn't pass its checks: this needs to change it too,"
            " so the user has to mend it or put it back first"
        )
        self.paths = list(paths)

    def details(self) -> dict[str, list[str]]:
        return {"paths": self.paths}


class ClaimedChangeError(CommandError):
    """It comes from a run that read someone else's words: it can only wait for you."""

    status = 403
    code = "needs_yes"

    def __init__(self) -> None:
        super().__init__("After reading someone else's words, this change waits for the user")


class KeepFiles(LibraryCommand[list[str]]):
    """Use these files from now on: None is one that goes. The library they make has passed its checks, or it is refused."""

    command = "library.keep"
    files: dict[str, str | None]
    scripts: Mapping[str, Described] = {}
    summary: str
    # The one space the scripts among `limited` are for from now on, whether their text changes or not
    space_id: UUID | None = None
    limited: tuple[str, ...] = ()

    async def apply(self, session: AsyncSession) -> Done[list[str]]:
        run = await run_at_work(session)
        if run is not None and run.tainted and not self.is_safe_from_outside():
            raise ClaimedChangeError
        await refuse_locked(session, [*self.files, *self.limited])
        files = {path: None if text is None else text.encode() for path, text in self.files.items()}
        await write_files(session, files, self.scripts, self.summary)
        await limit(session, self.limited, self.space_id)
        return Done(f"Changed the scripts: {self.summary}", sorted(files), self.space_id)

    def is_safe_from_outside(self) -> bool:
        """Whether it can do no harm, though someone else's words may have shaped it."""
        return False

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
    changed = differences(library, tree) if sound else tree.keys()
    result = await check(bench, tree, changed, packages, tidy=tidy and sound)
    async with bench.record.transaction() as session:
        await record_check(session, digest_of(result.tree), passed=result.passed)
    return result


async def checked_whole(bench: Bench, library: Library) -> Checked:
    """Everything in use, checked again: what checks it may have changed since. Nothing stops being used for it."""
    try:
        packages = await installed(bench, library.in_use)
    except PackageRefusedError as error:
        return Checked(library.in_use, (str(error),))
    return await check(bench, library.in_use, library.in_use.keys(), packages)


def differences(library: Library, tree: Tree) -> dict[str, bytes | None]:
    """What makes this tree of the one in use."""
    paths = sorted(tree.keys() | library.in_use.keys())
    return {path: tree.get(path) for path in paths if tree.get(path) != library.in_use.get(path)}


async def keep(  # noqa: PLR0913 - a change, and how it is kept
    bench: Bench,
    work: Work,
    wanted: Wanted,
    library: Library,
    *,
    made: Checked | None = None,
    by: type[KeepFiles] = KeepFiles,
) -> tuple[Library, bool]:
    """
    Check the change on the library as it is, and keep it. `ChecksFailedError` when it doesn't pass.

    `work`: the transactions it is written in, a run's own when it is one's. `library`: as `look_over` gave it, and as
    the change was made on: `ReadFirstError` when a file it writes changed meanwhile. False: there was nothing to change.
    `made`: the same change on this library, when it was checked already. `by`: the command that keeps it.
    """
    made_on, limited = library, [path for path, content in wanted.files.items() if content is not None]
    for _ in range(TRIES):
        if changed := [path for path in wanted.files if library.seen(path) != made_on.seen(path)]:
            raise ReadFirstError(changed)
        result, made = made or await checked(bench, library, wanted.files, tidy=True), None
        if not result.passed:
            raise ChecksFailedError(result.problems)
        files = differences(library, result.tree)
        if not files and not await _to_limit(bench, limited, wanted.space_id):
            return library, False
        if theirs := [
            path for path in files.keys() - wanted.files if library.folder.get(path) != library.in_use.get(path)
        ]:
            raise ChangedByHandError(sorted(theirs))
        said = {path: None if content is None else content.decode() for path, content in files.items()}
        command = by(
            files=said,
            scripts=dict(result.scripts),
            summary=wanted.summary,
            space_id=wanted.space_id,
            limited=tuple(limited),
        )
        async with work.transaction() as session:
            now = await settle(session)
            if now.in_use == library.in_use and all(now.seen(path) == library.seen(path) for path in files):
                await execute(session, command, actor=Actor.JESS)
                return await settle(session), True
        library = await look_over(bench, to_run=False)
    raise LibraryBusyError


async def _to_limit(bench: Bench, paths: Sequence[str], space_id: UUID | None) -> list[str]:
    async with bench.record.transaction() as session:
        return await not_limited(session, paths, space_id)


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
    """All your changes together, or, should they not pass, each by itself, and what is left again on what is in use then."""
    apart = [] if await _took(bench, library, library.edits) is None else units(library.edits)
    for unit in apart:
        now = await _settled(bench)
        edits = {path: now.edits[path] for path in unit if path in now.edits}
        if edits and (problem := await _took(bench, now, edits)) is not None:
            async with bench.record.transaction() as session:
                if (await settle(session)).edits.items() >= edits.items():
                    await note_problem(session, sorted(edits), problem, digest_of(now.with_files(edits)))
    now = await _settled(bench)
    return await _take_in(bench, now) if now.edits and now.in_use != library.in_use else now


async def ask_for_changed(session: AsyncSession, files: Collection[str]) -> None:
    """A card for each host that what you put in use yourself waits for, by hand or from a draft."""
    from jess.commands.library.services import ask_for_hosts, hosts_waited_for  # noqa: PLC0415 - which settles it too

    library = await settle(session)
    if waits := await hosts_waited_for(session, library, files):
        await ask_for_hosts(session, library.in_use, waits)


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
            await ask_for_changed(session, files)
    return None
