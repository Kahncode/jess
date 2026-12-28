"""
Plan a release: the next version, from the Conventional Commits since the last release, and its notes.

    uv run scripts/release.py [--version 1.2.0 | --version 1.2.0-rc.1] [--prerelease]
        [--commit SHA] [--github-output PATH] [--notes PATH]

It releases `--commit`, HEAD by default, which must have every version already tagged in its history: a release never
goes back to before another. The last release is the highest stable `v*` tag. Since it, a breaking change bumps the
major version (the minor one before 1.0), a `feat` the minor one, anything else the patch one; the first release is
0.1.0.
`--prerelease` makes the next `-rc.N`. `--version` overrides the computed version: it must be SemVer, without build
metadata, and higher than every existing version tag. The plan goes to `--github-output` (`version`, `tag`,
`prerelease`, `notes`) and the notes to `--notes`; without them, both are printed. Exits 1 with a reason when there is
nothing to release, or the commit or the override is refused.
"""

import argparse
import re
import secrets
import subprocess
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

# SemVer 2.0.0 without build metadata, which a container image tag can't hold ("+")
_IDENTIFIER = r"(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)"
SEMVER = re.compile(rf"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-({_IDENTIFIER}(?:\.{_IDENTIFIER})*))?$")
HEADER = re.compile(r"^(?P<type>[a-zA-Z]+)(?:\((?P<scope>[^)]*)\))?(?P<breaking>!)?: (?P<subject>\S.*)$")
BREAKING_FOOTER = re.compile(r"^BREAKING[ -]CHANGE: ", re.MULTILINE)
FIRST = "0.1.0"
SECTIONS = (("breaking", "Breaking changes"), ("feat", "Features"), ("fix", "Fixes"), ("other", "Other changes"))


class ReleaseError(Exception):
    """Nothing to release, or a commit or a version the owner gave that can't be released."""


@dataclass(frozen=True)
class Version:
    major: int
    minor: int
    patch: int
    prerelease: tuple[str, ...] = ()

    @classmethod
    def parse(cls, text: str) -> Version:
        match = SEMVER.match(text)
        if not match:
            msg = f"{text!r} is not a version such as 1.2.3 or 1.2.3-rc.1"
            raise ReleaseError(msg)
        major, minor, patch, pre = match.groups()
        return cls(int(major), int(minor), int(patch), tuple(pre.split(".")) if pre else ())

    def key(self) -> tuple:
        """SemVer precedence: a pre-release comes before its version, numeric identifiers compare as numbers."""
        pre = tuple((0, int(part), "") if part.isdigit() else (1, 0, part) for part in self.prerelease)
        return (self.major, self.minor, self.patch, (1,) if not self.prerelease else (0, pre))

    @property
    def stable(self) -> Version:
        return Version(self.major, self.minor, self.patch)

    def __str__(self) -> str:
        core = f"{self.major}.{self.minor}.{self.patch}"
        return f"{core}-{'.'.join(self.prerelease)}" if self.prerelease else core


@dataclass(frozen=True)
class Commit:
    sha: str
    message: str

    @property
    def subject(self) -> str:
        return self.message.split("\n", 1)[0].strip()

    @property
    def header(self) -> re.Match[str] | None:
        return HEADER.match(self.subject)

    @property
    def breaking(self) -> bool:
        header = self.header
        return bool(header and header["breaking"]) or bool(BREAKING_FOOTER.search(self.message))

    @property
    def section(self) -> str:
        if self.breaking:
            return "breaking"
        header = self.header
        kind = header["type"].lower() if header else ""
        return kind if kind in {"feat", "fix"} else "other"


@dataclass(frozen=True)
class Plan:
    version: Version
    notes: str

    @property
    def tag(self) -> str:
        return f"v{self.version}"


def next_version(last: Version | None, commits: Sequence[Commit]) -> Version:
    if last is None:
        return Version.parse(FIRST)
    sections = {commit.section for commit in commits}
    if "breaking" in sections:
        if last.major == 0:
            return Version(0, last.minor + 1, 0)
        return Version(last.major + 1, 0, 0)
    if "feat" in sections:
        return Version(last.major, last.minor + 1, 0)
    return Version(last.major, last.minor, last.patch + 1)


def next_candidate(stable: Version, existing: Iterable[Version]) -> Version:
    """`stable-rc.N`, N one more than the highest rc of that version already tagged."""
    numbers = [
        int(v.prerelease[1])
        for v in existing
        if v.stable == stable and len(v.prerelease) == 2 and v.prerelease[0] == "rc" and v.prerelease[1].isdigit()
    ]
    return Version(stable.major, stable.minor, stable.patch, ("rc", str(max(numbers, default=0) + 1)))


def check_override(version: Version, existing: Iterable[Version], *, prerelease: bool) -> None:
    if prerelease and not version.prerelease:
        msg = f"{version} is not a pre-release: give a version such as {version}-rc.1, or untick pre-release"
        raise ReleaseError(msg)
    highest = max(existing, key=Version.key, default=None)
    if highest is not None and version.key() <= highest.key():
        msg = f"{version} must be higher than the last version, {highest}"
        raise ReleaseError(msg)


def release_notes(commits: Sequence[Commit]) -> str:
    """Markdown, one section per kind of change, each commit as `**scope:** subject (sha)`, oldest first."""
    blocks = []
    for section, title in SECTIONS:
        lines = []
        for commit in commits:
            if commit.section != section:
                continue
            header = commit.header
            scope = f"**{header['scope']}:** " if header and header["scope"] else ""
            text = header["subject"] if header else commit.subject
            lines.append(f"- {scope}{text} ({commit.sha[:7]})")
        if lines:
            blocks.append(f"## {title}\n\n" + "\n".join(lines))
    return "\n\n".join(blocks) + "\n"


def plan(existing: Sequence[Version], commits: Sequence[Commit], *, override: str | None, prerelease: bool) -> Plan:
    """The release of `commits`, the ones since the last stable version of `existing`."""
    if not commits:
        msg = "No commit since the last release: nothing to release"
        raise ReleaseError(msg)
    if override:
        version = Version.parse(override)
        check_override(version, existing, prerelease=prerelease)
    else:
        version = next_version(last_stable(existing), commits)
        if prerelease:
            version = next_candidate(version, existing)
        elif version in existing:
            msg = f"{version} is already released"
            raise ReleaseError(msg)
    return Plan(version, release_notes(commits))


def last_stable(existing: Iterable[Version]) -> Version | None:
    return max((v for v in existing if not v.prerelease), key=Version.key, default=None)


# Git


def _git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout  # noqa: S603, S607


def read_tags(repo: Path, *merged: str) -> list[Version]:
    """The version tags, `--merged` or `--no-merged` into a commit; other `v*` tags are ignored."""
    versions = []
    for tag in _git("tag", "--list", "v*", *merged, cwd=repo).split():
        try:
            versions.append(Version.parse(tag.removeprefix("v")))
        except ReleaseError:
            continue
    return versions


def check_descends(repo: Path, commit: str) -> None:
    """Refuse a commit without every tagged version, pre-releases included, in its history."""
    missing = max(read_tags(repo, "--no-merged", commit), key=Version.key, default=None)
    if missing is not None:
        msg = f"{commit} doesn't come after v{missing}, already released: choose a later commit"
        raise ReleaseError(msg)


def read_commits(repo: Path, since: Version | None, commit: str) -> list[Commit]:
    """The commits up to `commit` since the tag of `since` (all of them without one), oldest first."""
    revisions = [f"v{since}..{commit}"] if since else [commit]
    out = _git("log", "--reverse", "--format=%H%x1f%B%x1e", *revisions, cwd=repo)
    commits = []
    for record in out.split("\x1e"):
        if "\x1f" in record:
            sha, message = record.strip("\n").split("\x1f", 1)
            commits.append(Commit(sha, message.strip()))
    return commits


def write_github_output(path: Path, release: Plan) -> None:
    delimiter = f"NOTES_{secrets.token_hex(16)}"
    with path.open("a", encoding="utf-8") as output:
        output.write(f"version={release.version}\ntag={release.tag}\n")
        output.write(f"prerelease={'true' if release.version.prerelease else 'false'}\n")
        output.write(f"notes<<{delimiter}\n{release.notes}{delimiter}\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Plan the next release: its version and notes.")
    parser.add_argument("--version", default="", help="the version to release instead of the computed one")
    parser.add_argument("--prerelease", action="store_true", help="release a pre-release (-rc.N)")
    parser.add_argument("--commit", default="HEAD", help="the commit to release (default: HEAD)")
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="the git repository (default: here)")
    parser.add_argument("--github-output", type=Path, help="append the plan to this file ($GITHUB_OUTPUT)")
    parser.add_argument("--notes", type=Path, help="write the notes to this file")
    args = parser.parse_args(argv)
    try:
        check_descends(args.repo, args.commit)
        existing = read_tags(args.repo)
        release = plan(
            existing,
            read_commits(args.repo, last_stable(existing), args.commit),
            override=args.version.strip() or None,
            prerelease=args.prerelease,
        )
    except ReleaseError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if args.github_output:
        write_github_output(args.github_output, release)
    if args.notes:
        args.notes.write_text(release.notes, encoding="utf-8")
    if not args.github_output and not args.notes:
        print(f"{release.tag}\n\n{release.notes}", end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
