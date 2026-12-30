"""
What Jess holds a package to before it is locked (D163): from the public index, by its hash, a week old, no known hole.

The sandbox brings the lock and what the index says of each package; this reads both, and refuses what it can't tell.
"""

import re
import tomllib
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from pydantic import AwareDatetime, BaseModel, TypeAdapter, ValidationError

from jess.commands.refused import CommandError
from jess.library.tree import LOCK, PROJECT, Tree

INDEX = "https://pypi.org"
# Where the index keeps its packages too: all an installation reaches
HOSTS = ("pypi.org", "files.pythonhosted.org")
MIN_AGE = timedelta(days=7)
# In the sandbox's image, so never installed for itself
BASE = "pydantic"
_NAME = r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,98}[A-Za-z0-9])?"
_VERSION = r"(?:~=|==|!=|<=|>=|<|>)\s?[0-9][A-Za-z0-9.!+_-]{0,60}(?:\.\*)?"
# A name, its extras and versions: never an address, a path, a marker or another index
_REQUIREMENT = re.compile(
    rf"({_NAME})(?:\[{_NAME}(?:,\s?{_NAME})*\])?\s?(?:{_VERSION}(?:,\s?{_VERSION}){{0,5}})?", re.ASCII
)
_DEPENDENCIES = re.compile(r"^dependencies = \[(?:[^\n]*\]|\n.*?^\])$", re.MULTILINE | re.DOTALL)
_SHA256 = re.compile(r"sha256:([0-9a-f]{64})")


class PackageRefusedError(CommandError):
    status = 422
    code = "package_refused"


class BadRequirementError(PackageRefusedError):
    code = "bad_requirement"

    def __init__(self, said: str) -> None:
        super().__init__(f"{said[:200]!r} isn't a package's name with its versions, such as openpyxl>=3.1")


class BadLockError(PackageRefusedError):
    code = "bad_lock"


class TooNewError(PackageRefusedError):
    code = "package_too_new"


class VulnerableError(PackageRefusedError):
    code = "package_vulnerable"


class IndexFile(BaseModel):
    sha256: str
    uploaded: AwareDatetime


class Vulnerability(BaseModel):
    id: str
    fixed_in: list[str]


class Published(BaseModel):
    """What the index says of one version."""

    name: str
    version: str
    files: list[IndexFile]
    vulnerabilities: list[Vulnerability]


_REPORT = TypeAdapter(list[Published])


@dataclass(frozen=True)
class Locked:
    name: str
    version: str
    hashes: frozenset[str]

    def __str__(self) -> str:
        return f"{self.name} {self.version}"


def name_of(requirement: str) -> str:
    """As the index compares names. Raises `BadRequirementError` for what is more than a name and versions."""
    if (found := _REQUIREMENT.fullmatch(requirement)) is None:
        raise BadRequirementError(requirement)
    return re.sub(r"[-_.]+", "-", found[1]).lower()


def beyond_base(requirements: Iterable[str]) -> list[str]:
    return sorted({each for each in requirements if name_of(each) != BASE})


def required(tree: Tree) -> list[str]:
    """What the project says it needs."""
    said = _toml(tree, PROJECT).get("project", {}).get("dependencies", [])
    if not isinstance(said, list):
        msg = f"{PROJECT} doesn't list its dependencies"
        raise BadLockError(msg)
    return [str(each) for each in said]


def with_required(tree: Tree, requirements: Iterable[str]) -> bytes:
    """The project's file with these dependencies, beside its base."""
    kept = [each for each in required(tree) if name_of(each) == BASE]
    wanted = [*kept, *beyond_base(requirements)]
    lines = "".join(f'    "{each}",\n' for each in wanted)
    was = tree[PROJECT].decode()
    now = _DEPENDENCIES.sub(lambda _: f"dependencies = [\n{lines}]", was, count=1).encode()
    if required({PROJECT: now}) != wanted:
        msg = f"{PROJECT} doesn't list its dependencies as I write them: dependencies = […] on lines of its own"
        raise BadLockError(msg)
    return now


def locked(tree: Tree) -> list[Locked]:
    """What the lock would have installed. Refused unless all of it comes from the index, each file with its hash."""
    entries = _toml(tree, LOCK).get("package", [])
    try:
        projects = [each for each in entries if each["source"] == {"virtual": "."}]
        read = {id(each): _read(each) for each in entries if each not in projects}
        (project,) = projects
        return [read[id(each)] for each in _installed(project, entries) if each is not project]
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        msg = f"{LOCK} can't be read"
        raise BadLockError(msg) from error


def _read(entry: dict[str, Any]) -> Locked:
    name, version = str(entry["name"]), str(entry.get("version"))
    if entry["source"] != {"registry": f"{INDEX}/simple"}:
        msg = f"{name} doesn't come from the public package index"
        raise BadLockError(msg)
    files = [*entry.get("wheels", []), *([entry["sdist"]] if "sdist" in entry else [])]
    found = [_SHA256.fullmatch(str(each.get("hash"))) for each in files]
    if not found or None in found:
        msg = f"{name} {version} is locked without its hash"
        raise BadLockError(msg)
    return Locked(name, version, frozenset(each[1] for each in found if each))


def _installed(project: dict[str, Any], entries: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    """The project and all it needs, on any system, without what only the checks use: that is in the sandbox's image."""
    waiting, seen = [(str(project["name"]), "")], set[tuple[str, str]]()
    given = set[int]()
    while waiting:
        if (wanted := waiting.pop()) in seen:
            continue
        seen.add(wanted)
        name, extra = wanted
        there = [each for each in entries if each["name"] == name]
        if not there:
            raise KeyError(name)
        for each in there:
            if id(each) not in given:
                given.add(id(each))
                yield each
            needs = each.get("optional-dependencies", {}).get(extra, []) if extra else each.get("dependencies", [])
            waiting += [(need["name"], one) for need in needs for one in ("", *need.get("extra", ()))]


def judge(tree: Tree, report: bytes, now: datetime) -> None:
    """Raise `PackageRefusedError` unless every package that would be installed may be used."""
    try:
        said = {(each.name, each.version): each for each in _REPORT.validate_json(report)}
    except ValidationError as error:
        msg = "The package index didn't say what it knows of these packages"
        raise PackageRefusedError(msg) from error
    for each in locked(tree):
        if (published := said.get((each.name, each.version))) is None:
            msg = f"The package index says nothing of {each}: I can't tell whether it is safe"
            raise PackageRefusedError(msg)
        _judge(each, published, now)


def _judge(package: Locked, published: Published, now: datetime) -> None:
    uploaded = {each.sha256: each.uploaded for each in published.files}
    if package.hashes - uploaded.keys():
        msg = f"A file of {package} isn't the one the package index has: its hash differs"
        raise BadLockError(msg)
    judge_release(str(package), max(uploaded[each] for each in package.hashes), published.vulnerabilities, now)


def judge_release(package: str, newest: datetime, holes: Sequence[Vulnerability], now: datetime) -> None:
    """The rules for one version, of whichever index: a week old, and no known hole."""
    if newest > now - MIN_AGE:
        msg = f"{package} was published on {newest:%Y-%m-%d}: I take a version once it is {MIN_AGE.days} days old"
        raise TooNewError(msg)
    if holes:
        ids = ", ".join(each.id for each in holes)
        fixed = ", ".join(sorted({version for each in holes for version in each.fixed_in}))
        msg = f"{package} has a known vulnerability ({ids}), {f'fixed in {fixed}' if fixed else 'with no fix yet'}"
        raise VulnerableError(msg)


def _toml(tree: Tree, path: str) -> dict[str, Any]:
    try:
        return tomllib.loads(tree[path].decode())
    except (KeyError, ValueError) as error:
        msg = f"{path} can't be read"
        raise BadLockError(msg) from error
