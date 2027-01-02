"""
Whether a change to the library keeps what every script does (tech §4.6): what code can tell, and nothing else.

Every test there was is there word for word, and passed. What each script says of itself, takes, gives and needs is the
same. Anything else is said in words: it takes a new test, and Activity says what is different.
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.library_models import LibraryFile
from jess.library.checks import Checked
from jess.library.described import description_of, packages_of
from jess.library.graph import users_of
from jess.library.needing import all_needs
from jess.library.tree import Tree, is_script, is_test, script_name


@dataclass(frozen=True)
class Types:
    """What a script takes and gives, as JSON Schemas."""

    takes: dict[str, Any] | None
    gives: dict[str, Any] | None


# Of a script that came with Jess and was never checked here
NOT_RECORDED = Types(None, None)


async def types_of(session: AsyncSession) -> dict[str, Types]:
    rows = await session.execute(select(LibraryFile.path, LibraryFile.takes, LibraryFile.gives))
    return {path: Types(takes, gives) for path, takes, gives in rows.all() if is_script(path)}


def not_the_same(before: Tree, was: Mapping[str, Types], checked: Checked) -> list[str]:
    """What is no longer as it was, in words. Empty: every script does what it did."""
    return list(_differences(before, was, checked))


def _differences(before: Tree, was: Mapping[str, Types], checked: Checked) -> Iterator[str]:
    now = checked.tree
    for path in sorted(before):
        if path not in now:
            yield f"{path} is gone"
        elif is_test(path) and now[path] != before[path]:
            yield f"the tests in {path} changed"
        elif is_script(path) and description_of(now[path]) != description_of(before[path]):
            yield f"the script {script_name(path)} says something else of what it does"
    if packages_of(now) != packages_of(before):
        yield "the library needs other packages"
    touched = users_of([each for each in {*before, *now} if before.get(each) != now.get(each)], {**before, **now})
    for path in sorted(each for each in before if is_script(each) and each in now):
        if all_needs(path, now) != all_needs(path, before):
            yield f"the script {script_name(path)} needs other tools, services, keys or packages"
        said, types = checked.scripts.get(path), was.get(path)
        if types == NOT_RECORDED and path not in touched:
            continue  # Nothing to compare with, and nothing it is made of changed
        if said is not None and types is not None and types != Types(said.takes, said.gives):
            yield f"the script {script_name(path)} takes or gives something else"
