"""
Keeping a script that watches (tech §3.3, D199), though it was written from the words of the page it watches.

It is used at once, where any other change from such words waits as a draft: all it can do is turn a text into an
answer. Code holds it to that here, whoever wrote it and whatever they were told.
"""

from collections.abc import Mapping
from typing import Self

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Done
from jess.commands.library.changing import KeepFiles
from jess.commands.library.recorded import record_check, settle
from jess.library.ruling import WATCH, impure, stands_on
from jess.library.tree import digest_of, script_name, script_path, test_of

PREFIX = "watch_"
_TESTS_IMPORT = frozenset({"pytest"})


def is_watch_script(path: str) -> bool:
    """Its script or its tests: they may hold words of the page, so no model gets them as Jess's own."""
    return path.startswith(script_path(PREFIX).removesuffix(".py"))


def is_only_a_watch(files: Mapping[str, str | None]) -> bool:
    """One script that watches and its tests, and nothing else: each made of what it is given alone."""
    script = next((path for path in files if is_watch_script(path) and not path.endswith("_test.py")), None)
    if script is None or not files.keys() <= {script, test_of(script)} or None in files.values():
        return False
    code, tests = (files.get(script) or "").encode(), (files.get(test_of(script)) or "").encode()
    also = _TESTS_IMPORT | {f"library.scripts.{script_name(script)}"}
    return stands_on(WATCH, code) and not any(impure(code, WATCH)) and not any(impure(tests, WATCH, also))


class KeepWatch(KeepFiles):
    """Use this script that watches from now on. From a run that read someone else's words too, when it is only that."""

    command = "library.keep_watch"

    def is_safe_from_outside(self) -> bool:
        return is_only_a_watch(self.files)

    async def apply(self, session: AsyncSession) -> Done[list[str]]:
        return await super().apply(session)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        path = script_path(f"{PREFIX}example")
        files: dict[str, str | None] = {path: f"import {WATCH.module}\n", test_of(path): '"""Its tests."""\n'}
        made = (await settle(session)).with_files({name: (text or "").encode() for name, text in files.items()})
        await record_check(session, digest_of(made), passed=True)
        return cls(files=files, summary="tell when the shop opens")
