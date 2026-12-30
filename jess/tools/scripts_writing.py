"""
Writing a script of the library (tech §4.6): checked first, and kept only once it passed.

After reading someone else's words, a change waits for you (`jess.commands.library.drafts`).
"""

from collections.abc import Sequence
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.raising import RaiseApproval
from jess.commands.library.changing import (
    ChecksFailedError,
    KeepFiles,
    ReadFirstError,
    Wanted,
    checked,
    differences,
    keep,
    look_over,
)
from jess.commands.library.decided import not_limited, refuse_locked
from jess.commands.library.drafts import Different, DraftKind, Example, KeepDraft, Why
from jess.commands.library.listing import ScriptFound, nearest
from jess.commands.library.recorded import Library
from jess.commands.library.services import ask_for_hosts, hosts_waited_for
from jess.commands.refused import CommandError
from jess.commands.spaces import SpaceNotFoundError
from jess.commands.workspaces.kept import is_tainted
from jess.db.library_models import LibraryRead
from jess.db.models import Space
from jess.library.bench import Bench
from jess.library.described import description_of
from jess.library.graph import imported
from jess.library.tree import is_module, is_test
from jess.outside.sources import Whose, declare
from jess.tools.registry import NOT_SUB_RUNS, Call, Result, tool
from jess.tools.scripts import FileRead, Wanting, modules_for, note_read, shown

_NEAR_AT_MOST = 3
_NOTHING = "Nothing changed: the library has this already"


class SayWhatChangesError(CommandError):
    status = 422
    code = "say_what_changes"

    def __init__(self) -> None:
        super().__init__(
            "This conversation read someone else's words, so the change waits for the user: say in `different` what"
            " would change, with one example in `before` and `after`"
        )


def _a_module(path: str) -> str:
    if not is_module(path):
        msg = "library/shared/<name>.py or library/scripts/<name>.py, in lower case, or <name>_test.py beside it"
        raise ValueError(msg)
    return path


ModulePath = Annotated[str, AfterValidator(_a_module)]
Text = Annotated[str, StringConstraints(max_length=60_000), AfterValidator(lambda text: text.replace("\0", ""))]


class FileWanted(Wanting):
    path: ModulePath
    # All of the file, from now on. Null: it goes
    text: Text | None


class WriteWanted(Wanting):
    # Everything the change needs, tests included: it is kept whole, or not at all
    files: Annotated[list[FileWanted], Field(min_length=1, max_length=20)]
    # In a few plain words: "add up a column of a table"
    why: Why
    # Limits the scripts among them to one space. Null: as they are, a new one being for every space
    space_id: UUID | None = None
    # Only when it waits for the user: what would be different, in plain words, with one example
    different: Different | None = None
    before: Example | None = None
    after: Example | None = None


class Written(BaseModel):
    # What is in use from now on, as the checks formatted it
    files: list[FileRead] = []
    # It waits for the user instead: nothing changed yet
    waits: UUID | None = None
    # What was there already and looks like it: use one of these in its place, or what they share, if it fits
    near: list[ScriptFound] = []
    # By script: the hosts it waits for, not in use, until the user allows them on the card they got. One they said no
    # to has no card
    hosts: dict[str, list[str]] = {}


declare(Written, Whose.YOURS)


async def _refuse_unread(session: AsyncSession, call: Call, library: Library, paths: Sequence[str]) -> None:
    query = select(LibraryRead).where(LibraryRead.run_id == call.held.id)
    read = {each.path: (each.version, each.in_folder) for each in (await session.execute(query)).scalars()}
    # One that is nowhere has nothing to write over
    there = {path: seen for path in paths if (seen := library.seen(path)) != (None, None)}
    if unread := [path for path, seen in there.items() if seen != read.get(path)]:
        raise ReadFirstError(unread)


@tool(
    "scripts_write",
    "Write a script, or change one, for work that will serve again. Look for one with scripts_find first, and build on"
    " what library/shared/ has: a helper two scripts need goes there. A script is library/scripts/<name>.py: a docstring"
    " that says in plain words what it does, in 160 bytes at most; `class Given(BaseModel)` and `class Answer(BaseModel)`"
    " (pydantic), and `def run(given: Given) -> Answer`. It starts in the folder of the task's files. What it needs is"
    " said once, with `from library.needs import Needs` and"
    ' `NEEDS = Needs(packages=("openpyxl>=3.1",), tools=("mail_find",), hosts=("api.example.com",), keys=("Example",))`.'
    " `tools`: yours, which it calls as functions, `from library.jess import mail_find`: scripts_read with a tool's name"
    " says what it takes and gives. One of a connected service is used through `services_use`. `hosts`: what it reaches over HTTPS, asked to the user once each when it has a tool;"
    ' without a tool it may name any, or "*". `keys`: the name of one key the user saved, which JESS_KEY stands for in a'
    " header. library.jess also has `decide`, one typed decision by a model; and for a script that asks the user, which"
    " starts again with their answer, `once`, for a request that may not be made twice, and `now`. In a test, give"
    " stand-ins for these. Its tests are beside it, in <name>_test.py. Nothing changes unless"
    " the format, lint and type checks pass, with the tests of all that uses what you change.",
    WriteWanted,
    given_to=NOT_SUB_RUNS,
    answers=Written,
    commands=(KeepFiles, KeepDraft, RaiseApproval),
)
async def write(call: Call, wanted: WriteWanted) -> Result:
    bench = Bench.of(call.held)
    library = await look_over(bench, to_run=False)
    async with call.transaction() as session:
        await refuse_locked(session, [each.path for each in wanted.files])
        await _refuse_unread(session, call, library, [each.path for each in wanted.files])
        if wanted.space_id is not None and await session.get(Space, wanted.space_id) is None:
            raise SpaceNotFoundError
        waits, before = await is_tainted(session, call.held), await modules_for(session, call, library)
    files = {each.path: None if each.text is None else each.text.encode() for each in wanted.files}
    near = _near(library, files, before)
    if waits:
        return await _to_wait(call, bench, library, wanted, near)
    after, changed = await keep(bench, call.work, Wanted(files, wanted.why, wanted.space_id), library)
    written = [path for path in files if path in after.in_use]
    async with call.transaction() as session:
        await note_read(session, call, after, written)
        waiting = await hosts_waited_for(session, after, files)
        cards = await ask_for_hosts(session, after.in_use, waiting)
    said = f"Changed the scripts: {wanted.why}" if changed else _NOTHING
    content = Written(files=[shown(after, each) for each in written], near=near, hosts=waiting)
    return Result(said, content, cards[0].id if cards else None)


async def _to_wait(call: Call, bench: Bench, library: Library, wanted: WriteWanted, near: list[ScriptFound]) -> Result:
    """It learned from someone else's words: checked all the same, and kept apart until the user says yes."""
    if wanted.different is None or wanted.before is None or wanted.after is None:
        raise SayWhatChangesError
    files = {each.path: None if each.text is None else each.text.encode() for each in wanted.files}
    result = await checked(bench, library, files, tidy=True)
    if not result.passed:
        raise ChecksFailedError(result.problems)
    made = {path: content for path, content in differences(library, result.tree).items() if is_module(path)}
    async with call.transaction() as session:
        # A limit to one space is a change too, to a script that stays as it is
        for path in await not_limited(session, [each for each in files if files[each] is not None], wanted.space_id):
            made.setdefault(path, library.in_use.get(path))
    if not made:
        return Result(_NOTHING, Written(near=near))
    draft = KeepDraft(
        kind=DraftKind.SCRIPT,
        files={path: None if content is None else content.decode() for path, content in made.items()},
        why=wanted.why,
        different=wanted.different,
        before=wanted.before,
        after=wanted.after,
        space_id=wanted.space_id,
    )
    kept = await call.execute(draft)
    return Result("Kept a change for the user to look at", Written(waits=kept.value.id, near=near))


def _near(library: Library, files: dict[str, bytes | None], there: Sequence[ScriptFound]) -> list[ScriptFound]:
    """What was there and looks like what is new here, but for what it is written on already."""
    new = {path: content for path, content in files.items() if content is not None and path not in library.in_use}
    known = files.keys() | {each for path in new for each in imported(path, library.with_files(files))}
    others = [each for each in there if each.path not in known]
    words = " ".join(f"{path.rpartition('/')[2]} {description_of(new[path])}" for path in new if not is_test(path))
    return nearest(others, words, _NEAR_AT_MOST) if words else []
