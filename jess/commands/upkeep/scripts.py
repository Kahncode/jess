"""
What the upkeep has to look at in the script library, found by code (tech §4.6): no model is called without a reason.

A module is looked at with its tests once either changed. The reasons: a function nearly the same as another module's,
one of its own that nothing uses, or a module too long to read. Those looked at together are a group, so a run never has
the whole library. A planning rule, a reader of files or of an app you import from, and a script that watches are left as
they are, as is what you pinned, locked, or changed by hand and isn't in use.
"""

import ast
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import cached_property

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.from_apps.writing import is_importer
from jess.commands.library.listing import shared_offers
from jess.commands.library.recorded import Library
from jess.commands.library.used_by import routines_of_scripts
from jess.commands.readers.kinds import is_reader
from jess.commands.runs.registry import every_routine
from jess.commands.tidying.grouping import Group, grouped
from jess.commands.upkeep.alike import Function, functions_of, nearly_the_same
from jess.commands.watching.keeping import is_watch_script
from jess.db.change_models import Change, ChangeSet
from jess.db.library_models import LibraryFile
from jess.db.skill_models import SkillRow
from jess.db.time_models import Run
from jess.library.graph import parsed, users_of
from jess.library.ruling import is_rule
from jess.library.tree import Tree, digest_of, is_module, is_script, is_test, module_of, script_name, seed, test_of

# In one group, and so in one call of a model
MOST_MODULES, MOST_TEXT = 4, 60_000
UNUSED_AFTER = timedelta(days=90)
_LONG = 300
_WATCH_FAILS = "A script that watches fails its checks: it isn't yours to change"


@dataclass(frozen=True)
class Shelf:
    """The library as it is now, and which of its modules may be changed."""

    tree: Tree
    free: frozenset[str]
    # By module: what is out of order in it, in words
    reasons: Mapping[str, Sequence[str]] = field(default_factory=dict)
    # By module: those with a function nearly the same
    twins: Mapping[str, Sequence[str]] = field(default_factory=dict)

    @cached_property
    def digests(self) -> dict[str, str]:
        """Each module that may be changed, with its tests."""
        return {path: digest_of(self.files(path)) for path in self.free}

    def files(self, path: str) -> dict[str, bytes]:
        return {each: self.tree[each] for each in (path, test_of(path)) if each in self.tree}

    def groups(self, changed: Collection[str]) -> list[Group]:
        """The changed ones with something out of order, each once, with those it is nearly the same as."""
        wanted = [path for path in changed if self.reasons.get(path) and self.fits([path])]
        return grouped(wanted, self._beside, MOST_MODULES)

    def _beside(self, path: str) -> list[str]:
        found = [path]
        for each in self.twins.get(path, ()):
            if self.fits([*found, each]):
                found.append(each)
        return found[1:]

    def fits(self, paths: Sequence[str]) -> bool:
        """Whether a model can have them all in one call."""
        return sum(len(content) for path in paths for content in self.files(path).values()) <= MOST_TEXT

    def told(self, paths: Sequence[str], reasons: Sequence[str]) -> str:
        """What a model gets of a group: these modules whole, and what the shared ones offer."""
        said = ["What is out of order, as code found it:", *(f"- {each}" for each in reasons)]
        for path in paths:
            said += [f"\n`{each}`:\n{content.decode()}" for each, content in self.files(path).items()]
        return "\n".join([*said, "\nWhat library/shared/ offers:", *shared_offers(self.tree)])


def look(library: Library, kept: Collection[str]) -> Shelf:
    """`kept`: those you pinned or locked."""
    tree = library.in_use
    free = {path for path in tree if is_module(path) and not is_test(path) and _is_free(library, path, kept)}
    functions = {path: functions_of(tree[path]) for path in sorted(free)}
    reasons: dict[str, list[str]] = {path: [] for path in functions}
    twins: dict[str, list[str]] = {path: [] for path in functions}
    paths = list(functions)
    for at, path in enumerate(paths):
        for other in paths[at + 1 :]:
            for one, two in _pairs(functions[path], functions[other]):
                said = f"`{one.name}` in {path} and `{two.name}` in {other} are nearly the same"
                reasons[path].append(said)
                reasons[other].append(said)
                twins[path] += [other] if other not in twins[path] else []
                twins[other] += [path] if path not in twins[other] else []
        reasons[path] += _by_itself(path, tree)
    return Shelf(tree, frozenset(free), reasons, twins)


def _is_free(library: Library, path: str, kept: Collection[str]) -> bool:
    if path in kept or is_rule(library.in_use[path]) or is_watch_script(path):
        return False
    if is_script(path) and (is_reader(name := script_name(path)) or is_importer(name)):
        return False
    return all(library.folder.get(each) == library.in_use.get(each) for each in (path, test_of(path)))


def _pairs(ours: Sequence[Function], theirs: Sequence[Function]) -> list[tuple[Function, Function]]:
    return [(one, two) for one in ours for two in theirs if nearly_the_same(one, two)]


def _by_itself(path: str, tree: Tree) -> list[str]:
    said = [f"nothing uses `{name}` in {path}" for name in _of_no_use(path, tree)]
    if (lines := tree[path].count(b"\n")) > _LONG:
        said.append(f"{path} has {lines} lines: a module has {_LONG} at most, and what it could share is in none")
    return said


def _of_no_use(path: str, tree: Tree) -> list[str]:
    """Its own functions, by a name that starts with `_`, that neither it nor its tests name anywhere else."""
    code = parsed(tree[path])
    own = [each.name for each in (code.body if code is not None else ()) if isinstance(each, ast.FunctionDef)]
    text = b"\n".join([tree[path], tree.get(test_of(path), b"")]).decode()
    return [name for name in own if name.startswith("_") and text.count(name) == 1]


def may_be_told(problems: Sequence[str], tree: Tree) -> list[str]:
    """What the checks said, less what is about a script that watches: it may hold words of the page it watches."""
    theirs = {script_name(path) for path in tree if is_watch_script(path)}
    return [_WATCH_FAILS if any(name in each for name in theirs) else each for each in problems]


def named_in(problems: Sequence[str], tree: Tree) -> list[str]:
    """The modules that what the checks said is about."""
    text = "\n".join(problems)
    return sorted({module_of(path) for path in tree if is_module(path) and path in text})


async def unused(session: AsyncSession, shelf: Shelf, now: datetime) -> list[str]:
    """The modules nothing used for 90 days, nor changed: no run, no script, no skill in use, and no routine that is there."""
    since = now - UNUSED_AFTER
    changed = (
        select(LibraryFile.path)
        .join(Change, (Change.row_id == LibraryFile.id) & (Change.table_name == LibraryFile.__tablename__))
        .join(ChangeSet, ChangeSet.id == Change.change_set_id)
        .group_by(LibraryFile.path)
        .having(func.max(ChangeSet.created_at) > since)
    )
    recent = {module_of(path) for path in (await session.execute(changed)).scalars()}
    ran = select(Run.script).where(Run.script.is_not(None), Run.started_at > since).distinct()
    used = {str(name) for name in (await session.execute(ran)).scalars()}
    named = select(func.unnest(SkillRow.scripts)).where(SkillRow.text.is_not(None))
    used |= {str(name) for name in (await session.execute(named)).scalars()}
    there = await every_routine(session)
    used |= {name for name, routines in (await routines_of_scripts(session)).items() if routines & there.keys()}
    ours = seed()

    def is_unused(path: str) -> bool:
        if path in recent or path in ours:
            return False
        if is_script(path):
            return script_name(path) not in used
        return not {module_of(each) for each in users_of([path], shelf.tree)} - {path}

    return sorted(filter(is_unused, shelf.free))
