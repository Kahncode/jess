"""
What the run that keeps the scripts in order works with (tech §4.6).

The library as it is, the model it asks, and what becomes of an answer.
"""

from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from jess.commands.layer import Actor, execute
from jess.commands.library.changing import KeepFiles, Wanted, differences, keep, look_over
from jess.commands.library.drafts import Different, DraftKind, Example, KeepDraft, Why, plain_text
from jess.commands.library.locking import kept_as_they_are
from jess.commands.library.recorded import Library
from jess.commands.runs.leases import HeldRun
from jess.commands.upkeep.asking import Asked, in_tries
from jess.commands.upkeep.looks import Looked, not_looked_at, note_looked_at
from jess.commands.upkeep.same import not_the_same, types_of
from jess.commands.upkeep.scripts import Shelf, look
from jess.library.bench import Bench
from jess.library.checks import Checked
from jess.library.described import misshapen
from jess.library.tree import SHARED, Tree, is_module, is_script, module_of, test_of

_COMMANDS = frozenset({KeepFiles.command, KeepDraft.command})


class FileWritten(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str
    # The whole of it. Null: it goes
    text: Annotated[str, StringConstraints(max_length=60_000), AfterValidator(plain_text)] | None


class Tidied(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Empty: it is better as it is
    files: Annotated[list[FileWritten], Field(max_length=20)] = []
    why: Why
    different: Different | None = None
    before: Example | None = None
    after: Example | None = None


# What is done with an answer: why it can't be used, or None
type Act = Callable[[Tidied], Awaitable[str | None]]


@dataclass
class Work:
    """What one run of the upkeep has at hand, and what it did so far."""

    held: HeldRun
    bench: Bench
    library: Library
    shelf: Shelf
    changed: int = 0
    drafts: int = 0
    # What it couldn't do, in words
    left: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        said = f"Changed the scripts {self.changed} times, and kept {self.drafts} changes for you"
        return ". ".join([said, *self.left])


async def look_now(held: HeldRun, bench: Bench) -> tuple[Library, Shelf]:
    library = await look_over(bench, to_run=False)
    async with held.record.transaction() as session:
        return library, look(library, await kept_as_they_are(session))


async def ask(
    work: Work, paths: Sequence[str], reasons: Sequence[str], act: Act, so_far: Mapping[str, bytes | None] | None = None
) -> bool:
    """`so_far`: what was written already and isn't in use yet, which the answer comes on top of. False: nothing passed."""
    tree = work.library.with_files(so_far or {})
    told = replace(work.shelf, tree=tree).told(paths, reasons)

    def problem(answer: Tidied) -> str | None:
        return _problem(work.library, tree, paths, answer)

    if passed := await in_tries(work.held, Asked("keep-scripts", told, Tidied, problem), act):
        return passed
    work.left.append(f"Nothing I wrote for {', '.join(paths)} passed")
    return False


def _problem(library: Library, tree: Tree, paths: Collection[str], answer: Tidied) -> str | None:
    """Only what it was shown may change, and a new shared module may come."""
    wrong = list[str]()
    for each in answer.files:
        module = module_of(each.path)
        if not is_module(each.path) or (module not in paths and (module in tree or not module.startswith(SHARED))):
            wrong.append(f"{each.path} isn't yours to change: only the modules above, or a new one in {SHARED}")
        elif module not in paths and {module, test_of(module)} & library.folder.keys():
            wrong.append(f"{each.path} is the user's own, not in use: give the new module another name")
        elif is_script(module) and each.text is None:
            wrong.append(f"{each.path} stays: a script is never removed here")
    made = {**tree, **files_of(answer)}
    return "\n".join(wrong or misshapen({path: text for path, text in made.items() if text is not None})) or None


def files_of(answer: Tidied) -> dict[str, bytes | None]:
    return {each.path: None if each.text is None else each.text.encode() for each in answer.files}


async def what_differs(work: Work, result: Checked) -> list[str]:
    """What a script would no longer do as it did, in words."""
    async with work.held.record.transaction() as session:
        was = await types_of(session)
    return not_the_same(work.library.in_use, was, result)


async def use_or_draft(work: Work, answer: Tidied, files: Mapping[str, bytes | None], result: Checked) -> str | None:
    """What passed is used when every script does what it did, and waits for you otherwise. Why it can't, if so."""
    if not (more := await what_differs(work, result)):
        await use(work, Wanted(files, answer.why), result)
        return None
    if answer.different is None or answer.before is None or answer.after is None:
        return (
            f"This changes more than how it is written: {'; '.join(more)}. Keep all of that as it was. If it can't be,"
            " say in `different`, `before` and `after` what the user would see"
        )
    made = {path: content for path, content in differences(work.library, result.tree).items() if is_module(path)}
    texts = {path: None if content is None else content.decode() for path, content in made.items()}
    said = {"why": answer.why, "different": answer.different, "before": answer.before, "after": answer.after}
    await keep_apart(work, KeepDraft.model_validate({"kind": DraftKind.SCRIPT, "files": texts, **said}))
    return None


async def use(work: Work, wanted: Wanted, made: Checked | None = None) -> None:
    _, changed = await keep(work.bench, work.held.work(_COMMANDS), wanted, work.library, made=made)
    work.changed += changed
    work.library, work.shelf = await look_now(work.held, work.bench)


async def keep_apart(work: Work, draft: KeepDraft) -> None:
    async with work.held.work(_COMMANDS).transaction() as session:
        await execute(session, draft, actor=Actor.JESS)
    work.drafts += 1


async def new_among(work: Work, digests: Mapping[str, str]) -> set[str]:
    async with work.held.record.transaction() as session:
        return await not_looked_at(session, Looked.SCRIPT, digests)


async def note(work: Work, digests: Mapping[str, str]) -> None:
    async with work.held.record.transaction() as session:
        await note_looked_at(session, Looked.SCRIPT, digests)
