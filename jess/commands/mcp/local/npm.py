"""
What Jess holds a package of Node's index to before it runs (D163), by the rules of Python's (`library.published`).

From the public index, by its hash, a week old, no known hole. The sandbox brings the lock and what the index says; this
reads both, and refuses what it can't tell.
"""

import json
import re
from collections.abc import Iterator
from datetime import datetime
from typing import Any

from pydantic import AwareDatetime, BaseModel, ValidationError

from jess.commands.library.published import BadLockError, PackageRefusedError, VulnerableError, judge_release

INDEX = "https://registry.npmjs.org"
HOSTS = ("registry.npmjs.org",)
PROJECT, LOCK, REPORT = "package.json", "package-lock.json", "report.json"
_INSIDE = "node_modules/"
_SHA512 = re.compile(r"sha512-[A-Za-z0-9+/]{86}==")


class _Release(BaseModel):
    name: str
    version: str
    integrity: str | None
    uploaded: AwareDatetime


class _Hole(BaseModel):
    id: str
    package: str
    range: str


class _Report(BaseModel):
    packages: list[_Release]
    holes: list[_Hole]


def project(asked: str) -> bytes:
    """A project of ours that needs this package alone."""
    at = asked.find("@", 1)
    name, version = (asked, "latest") if at < 0 else (asked[:at], asked[at + 1 :])
    said = {"name": "a-server-of-jess", "version": "0.0.0", "private": True, "dependencies": {name: version}}
    return json.dumps(said).encode()


def version_of(lock: bytes, package: str) -> str:
    try:
        return str(json.loads(lock)["packages"][f"{_INSIDE}{package}"]["version"])
    except (ValueError, KeyError, TypeError) as error:
        msg = f"The lock doesn't have {package}"
        raise BadLockError(msg) from error


def judge(lock: bytes, report: bytes, now: datetime) -> None:
    """Raise `PackageRefusedError` unless every package that would be installed may be used."""
    try:
        said = _Report.model_validate_json(report)
    except ValidationError as error:
        msg = "The package index didn't say what it knows of these packages"
        raise PackageRefusedError(msg) from error
    known = {(each.name, each.version): each for each in said.packages}
    for name, version, integrity in _locked(lock):
        if (release := known.get((name, version))) is None:
            msg = f"The package index says nothing of {name} {version}: I can't tell whether it is safe"
            raise PackageRefusedError(msg)
        if release.integrity != integrity:
            msg = f"{name} {version} isn't the one the package index has: its hash differs"
            raise BadLockError(msg)
        judge_release(f"{name} {version}", release.uploaded, [], now)
    if said.holes:
        named = ", ".join(sorted({f"{each.package} {each.range} ({each.id})" for each in said.holes})[:5])
        msg = f"It needs packages with a known vulnerability: {named}"
        raise VulnerableError(msg)


def _locked(lock: bytes) -> Iterator[tuple[str, str, str]]:
    """Each with its hash. Refused unless all of it comes from the index."""
    try:
        entries: dict[str, dict[str, Any]] = json.loads(lock)["packages"]
        for path, entry in entries.items():
            if not path:
                continue  # the project
            name = str(entry.get("name") or path.rpartition(_INSIDE)[2])
            if entry.get("link") or not str(entry.get("resolved")).startswith(f"{INDEX}/"):
                msg = f"{name} doesn't come from the package index"
                raise BadLockError(msg)
            if not _SHA512.fullmatch(integrity := str(entry.get("integrity"))):
                msg = f"{name} is locked without its hash"
                raise BadLockError(msg)
            yield name, str(entry["version"]), integrity
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        msg = f"{LOCK} can't be read"
        raise BadLockError(msg) from error
