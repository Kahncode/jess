"""The next version and the notes, from the Conventional Commits since the last release."""

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "release.py"
sys.path.insert(0, str(SCRIPT.parent))

from release import Commit, ReleaseError, Version, main, plan, release_notes


def versions(*texts: str) -> list[Version]:
    return [Version.parse(text) for text in texts]


@pytest.mark.parametrize(
    ("tags", "messages", "expected"),
    [
        ((), ["chore: start"], "0.1.0"),
        (("0.1.0",), ["fix: a bug", "docs: a page"], "0.1.1"),
        (("0.1.0",), ["fix: a bug", "feat(api): a route"], "0.2.0"),
        (("0.1.3",), ["feat!: a new shape"], "0.2.0"),
        (("1.2.3",), ["feat(api)!: a new shape"], "2.0.0"),
        (("1.2.3",), ["fix: a bug\n\nBREAKING CHANGE: the old route is gone"], "2.0.0"),
        (("1.2.3",), ["feat: a route"], "1.3.0"),
        (("1.2.3",), ["Update README.md"], "1.2.4"),
        # Pre-releases of the next version don't count as the last release
        (("1.2.3", "1.3.0-rc.1"), ["feat: a route"], "1.3.0"),
    ],
)
def test_next_version(tags: tuple[str, ...], messages: list[str], expected: str) -> None:
    commits = [Commit(f"{i:040x}", message) for i, message in enumerate(messages)]
    assert str(plan(versions(*tags), commits, override=None, prerelease=False).version) == expected


@pytest.mark.parametrize(
    ("tags", "expected"),
    [(("0.1.0",), "0.2.0-rc.1"), (("0.1.0", "0.2.0-rc.1", "0.2.0-rc.9", "0.2.0-rc.10"), "0.2.0-rc.11")],
)
def test_a_prerelease_is_the_next_candidate(tags: tuple[str, ...], expected: str) -> None:
    release = plan(versions(*tags), [Commit("a" * 40, "feat: x")], override=None, prerelease=True)
    assert str(release.version) == expected


@pytest.mark.parametrize(
    ("override", "prerelease", "expected"),
    [("1.0.0", False, "1.0.0"), ("1.0.0-rc.1", True, "1.0.0-rc.1"), ("0.3.0-rc.1", False, "0.3.0-rc.1")],
)
def test_the_owner_overrides_the_version(override: str, *, prerelease: bool, expected: str) -> None:
    release = plan(
        versions("0.2.0", "0.3.0-alpha"), [Commit("a" * 40, "fix: x")], override=override, prerelease=prerelease
    )
    assert (release.tag, release.version.prerelease != ()) == (f"v{expected}", "-" in expected)


@pytest.mark.parametrize(
    ("override", "prerelease"),
    [
        ("v1.0.0", False),  # not SemVer: the v is the tag's
        ("1.0", False),
        ("1.0.0+build.1", False),  # an image tag can't hold build metadata
        ("0.2.0", False),  # already released
        ("0.1.9", False),  # lower than the last release
        ("0.3.0-alpha", False),  # equal to the last pre-release
        ("0.3.0", True),  # ticked pre-release, gave a stable version
    ],
)
def test_a_refused_override(override: str, *, prerelease: bool) -> None:
    with pytest.raises(ReleaseError):
        plan(versions("0.2.0", "0.3.0-alpha"), [Commit("a" * 40, "fix: x")], override=override, prerelease=prerelease)


def test_nothing_to_release_without_a_commit() -> None:
    with pytest.raises(ReleaseError):
        plan(versions("0.2.0"), [], override=None, prerelease=False)


def test_semver_precedence() -> None:
    ordered = ["1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-beta", "1.0.0-rc.2", "1.0.0-rc.10", "1.0.0", "1.0.1", "1.10.0"]
    shuffled = [ordered[i] for i in (5, 2, 7, 0, 4, 1, 6, 3)]
    assert sorted(shuffled, key=lambda text: Version.parse(text).key()) == ordered


def test_notes() -> None:
    commits = [
        Commit("1" * 40, "feat(api): add items (#20)"),
        Commit("2" * 40, "fix: keep the tick (#21)"),
        Commit("3" * 40, "refactor(db)!: rename a table\n\nBREAKING CHANGE: the old name is gone"),
        Commit("4" * 40, "docs: a guide"),
        Commit("5" * 40, "Merge something"),
    ]
    assert release_notes(commits) == (
        "## Breaking changes\n\n- **db:** rename a table (3333333)\n\n"
        "## Features\n\n- **api:** add items (#20) (1111111)\n\n"
        "## Fixes\n\n- keep the tick (#21) (2222222)\n\n"
        "## Other changes\n\n- a guide (4444444)\n- Merge something (5555555)\n"
    )


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)  # noqa: S607


def test_plan_from_a_repository(tmp_path: Path) -> None:
    """The golden path: tags and commits read from git, the plan written as the workflow reads it."""
    repo = tmp_path / "dépôt git"
    repo.mkdir()
    _git(repo, "init", "--quiet")
    for message in ["chore: start", "feat: before the release", "fix: after the release"]:
        _git(
            repo, "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "--allow-empty", "-m", message
        )
        if message.startswith("feat"):
            _git(repo, "tag", "v0.1.0")
    _git(repo, "tag", "v-not-a-version")
    output = tmp_path / "output"

    assert main(["--repo", str(repo), "--github-output", str(output)]) == 0

    lines = output.read_text(encoding="utf-8").splitlines()
    assert lines[:3] == ["version=0.1.1", "tag=v0.1.1", "prerelease=false"]
    assert lines[3].startswith("notes<<")
    assert lines[4:-1] == ["## Fixes", "", f"- after the release ({_short_head(repo)})"]
    assert lines[-1] == lines[3].removeprefix("notes<<")


def test_a_release_never_goes_back(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Only a commit after every tagged version, or a release candidate's own, can be released."""
    repo = tmp_path / "dépôt git"
    repo.mkdir()
    _git(repo, "init", "--quiet")
    for tag in ["v0.1.0", "before", "v0.2.0-rc.1", "after", "tip"]:
        _git(
            repo, "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "--allow-empty", "-m", "fix: x"
        )
        _git(repo, "tag", tag)

    assert main(["--repo", str(repo), "--commit", "before", "--version", "0.3.0"]) == 1
    assert "v0.2.0-rc.1" in capsys.readouterr().err
    assert main(["--repo", str(repo), "--commit", "v0.2.0-rc.1", "--version", "0.2.0"]) == 0
    capsys.readouterr()
    assert main(["--repo", str(repo), "--commit", "after"]) == 0
    # The notes stop at the commit: neither v0.1.0's own nor the tip's
    assert capsys.readouterr().out.count("- x (") == 3


def _short_head(repo: Path) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--short=7", "HEAD"],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
