"""
The scripts that fail their checks, mended by a model a part at a time (tech §4.6), never the whole library in one call.

A part is used as soon as the checks pass with it. While others fail with it, as when a new version of a tool finds
fault with many, it waits for them, and all are used together. The whole library is checked again after each that is
used, so what still fails is seen, and tried again the next time.
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from jess.commands.library.changing import checked, checked_whole
from jess.commands.upkeep.scripts import MOST_MODULES, may_be_told, named_in
from jess.commands.upkeep.working import Tidied, Work, ask, files_of, new_among, note, use_or_draft, what_differs
from jess.library.graph import users_of
from jess.library.tree import digest_of, is_script, module_of

# The tests only run once the format, the lint and the types pass, so one module may have to be mended twice
_ROUNDS = 2


@dataclass
class _Mending:
    work: Work
    reason: str
    # What goes with it: newer packages
    beside: Mapping[str, bytes | None]
    problems: Sequence[str]
    # What was mended, and only passes with what is still to mend
    waiting: dict[str, bytes | None] = field(default_factory=dict)
    rounds: Counter[str] = field(default_factory=Counter)
    # By module: how it was when it failed, noted once it is dealt with
    failing: dict[str, str] = field(default_factory=dict)

    async def part(self) -> list[str]:
        """The next to mend, within what a model gets in one call. The shared ones first: others may fail by them."""
        tree = self.work.library.with_files(self.waiting)
        shelf = replace(self.work.shelf, tree=tree)
        may = shelf.free | {module_of(path) for path in self.waiting}
        named = [path for path in named_in(self.problems, tree) if path in may and self.rounds[path] < _ROUNDS]
        if not self.beside:
            now = {path: _as_failing(self.work, path) for path in named if path in shelf.free}
            old = now.keys() - await new_among(self.work, now)
            named = [path for path in named if path not in old]
        found: list[str] = []
        for path in sorted(named, key=lambda each: (is_script(each), each)):
            if len(found) < MOST_MODULES and shelf.fits([*found, path]):
                found.append(path)
        return found

    async def mend(self, paths: Sequence[str]) -> bool:
        """Whether these were dealt with: used, kept for you, or waiting for the others."""
        work = self.work
        self.failing |= {path: _as_failing(work, path) for path in paths if path in work.shelf.free}
        before = work.changed, work.drafts, dict(self.waiting)

        async def act(answer: Tidied) -> str | None:
            return await self._act(paths, answer) if answer.files else None

        reasons = [f"{self.reason}:\n" + "\n\n".join(self.problems)]
        await ask(work, paths, reasons, act, self.waiting)
        return before != (work.changed, work.drafts, self.waiting)

    async def _act(self, paths: Sequence[str], answer: Tidied) -> str | None:
        work, files = self.work, {**self.waiting, **files_of(answer)}
        together = {**files, **self.beside}
        result = await checked(work.bench, work.library, together, tidy=True)
        problems = may_be_told(result.problems, result.tree)
        if not result.passed:
            ours = {*paths, *map(module_of, files_of(answer))}
            named = set(named_in(problems, result.tree))
            # A shared module is named by the failures of all that uses it too
            if named <= ours or any(is_script(path) for path in named & ours):
                return "\n\n".join(problems)
        if (self.beside or not result.passed) and (more := await what_differs(work, result)):
            return f"This has to keep what every script does, and its tests as they are, but {'; '.join(more)}"
        if not result.passed:
            self.waiting, self.problems = files, problems
            return None
        if (why := await use_or_draft(work, answer, together, result)) is None:
            self.waiting = {}
            # Their tests ran with it, and passed
            await self._settle({module_of(path) for path in users_of(files, result.tree)})
        return why

    async def passes(self) -> bool:
        """The whole library as it is now, checked again."""
        whole = await checked_whole(self.work.bench, self.work.library)
        self.problems = may_be_told(whole.problems, whole.tree)
        if whole.passed:
            await self._settle({*self.failing})
        return whole.passed

    async def _settle(self, paths: set[str]) -> None:
        if not self.beside:
            await note(self.work, {path: self.failing[path] for path in paths & self.failing.keys()})
        self.rounds.update(dict.fromkeys(paths, _ROUNDS))


def _as_failing(work: Work, path: str) -> str:
    # They passed as they are when they were last looked at
    return digest_of(work.shelf.files(path) | {"failing": b""})


async def mend(work: Work, problems: Sequence[str], reason: str, beside: Mapping[str, bytes | None]) -> bool:
    """Whether everything in use passes in the end. `beside`: used with what is mended, or not at all."""
    mending = _Mending(work, reason, beside, may_be_told(problems, work.library.in_use))
    while paths := await mending.part():
        used = work.changed, work.drafts
        if not await mending.mend(paths):
            if beside:
                return False
            mending.rounds.update(dict.fromkeys(paths, _ROUNDS))
            continue
        mending.rounds.update(paths)
        if (work.changed, work.drafts) != used and (beside or await mending.passes()):
            return True
    return False


async def all_pass(work: Work) -> bool:
    """Whether everything passes in the end: until then, nothing else can be changed."""
    whole = await checked_whole(work.bench, work.library)
    if whole.passed or await mend(work, whole.problems, "they fail their checks", {}):
        return True
    work.left.append("The scripts don't pass their checks any more")
    return False
