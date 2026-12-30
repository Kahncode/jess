"""
A local server's package (tech §5.2): looked up, then installed once you accepted the version, with all it needs.

By the script library's rules (D163), each in a run that reaches the index alone and holds no key. What was installed is
kept by its lock, as the library's is, and installed again from that same lock when it isn't there.
"""

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache
from pathlib import Path

from jess.commands.library import installing, published
from jess.commands.library.at_the_index import at_the_index
from jess.commands.library.published import PackageRefusedError
from jess.commands.mcp.local import npm
from jess.commands.mcp.local.configuration import Ecosystem
from jess.commands.workspaces import packages as kept
from jess.library import checks
from jess.library.bench import Bench
from jess.library.tree import LOCK, PROJECT, Tree
from jess.sandbox.client import Program

_PYTHON_PROJECT = """[project]
name = "a-server-of-jess"
version = "0"
requires-python = ">=3.14"
dependencies = [
    "{asked}",
]
"""


@dataclass(frozen=True)
class Wanted:
    ecosystem: Ecosystem
    name: str
    asked: str

    def tree(self, lock: str = "") -> Tree:
        """By the library's names, whichever index it is from: they are what a kept one is found by."""
        if self.ecosystem == "node":
            return {PROJECT: npm.project(self.asked), LOCK: lock.encode()}
        return {PROJECT: _PYTHON_PROJECT.format(asked=self.asked).encode(), LOCK: lock.encode()}


@dataclass(frozen=True)
class Release:
    version: str
    lock: str


async def look_up(bench: Bench, wanted: Wanted) -> Release:
    """The newest there is that may be used, or the one the configuration names. `PackageRefusedError` says why none."""
    if wanted.ecosystem == "python":
        start = {**wanted.tree(), LOCK: b"version = 1\nrequires-python = '>=3.14'\n"}
        lock = await installing.looked_up(bench, start, relock=True)
        [version] = [each.version for each in published.locked({**start, LOCK: lock}) if each.name == wanted.name]
        return Release(version, lock.decode())
    now = datetime.now(UTC)
    before = (now - published.MIN_AGE).isoformat(timespec="seconds").replace("+00:00", "Z")
    command = program("npm_look", npm.INDEX, before)
    asked = Program(command, {npm.PROJECT: npm.project(wanted.asked)}, limits=installing.LIMITS)
    ended = await at_the_index(bench, asked, npm.HOSTS, does="Looked up packages")
    lock = ended.files.get(npm.LOCK, b"")
    npm.judge(lock, ended.files.get(npm.REPORT, b""), now)
    return Release(npm.version_of(lock, wanted.name), lock.decode())


async def installed(bench: Bench, wanted: Wanted, lock: str) -> dict[str, bytes]:
    """The files of `packages/`, exactly as the accepted lock has them."""
    tree = wanted.tree(lock)
    if wanted.ecosystem == "python":
        return await installing.packages_of_lock(bench, tree)
    if (there := await asyncio.to_thread(kept.kept, tree)) is not None:
        return there
    files = {npm.PROJECT: tree[PROJECT], npm.LOCK: tree[LOCK]}
    asked = Program(program("npm_install", npm.INDEX), files, limits=installing.LIMITS)
    ended = await at_the_index(bench, asked, npm.HOSTS, does="Installed packages")
    found = {path: content for path, content in ended.files.items() if path.startswith("packages/")}
    if not found:
        msg = "The packages were installed, and nothing came back"
        raise PackageRefusedError(msg)
    await asyncio.to_thread(kept.keep, tree, found)
    return found


def program(name: str, *arguments: str) -> tuple[str, ...]:
    """The command of one of `programs/`, which runs in the sandbox and never here."""
    return (checks.PYTHON, "-I", "-B", "-c", _code(name), *arguments)


@cache
def _code(name: str) -> str:
    return (Path(__file__).parent / "programs" / f"{name}.py").read_text(encoding="utf-8")
