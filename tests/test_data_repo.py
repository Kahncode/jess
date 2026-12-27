"""The data repository (tech §1.13, §2.8), on a real git repository."""

import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from jess.data_repo import Area, DataRepo, DataRepoError

START = datetime(2026, 12, 1, 9, tzinfo=UTC)


class Clock:
    now = START

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def repo(tmp_path: Path, clock: Clock) -> DataRepo:
    repo = DataRepo(tmp_path / "dätä folder", clock)
    repo.create()
    return repo


def _git(folder: Path, *args: str) -> list[str]:
    command = ["git", "-C", str(folder), *args]
    return subprocess.run(command, check=True, capture_output=True, encoding="utf-8").stdout.splitlines()  # noqa: S603


def _log(folder: Path, form: str = "%s") -> list[str]:
    return _git(folder, "log", f"--format={form}")


def _files(folder: Path) -> dict[str, bytes]:
    found = [path for path in folder.rglob("*") if path.is_file()]
    relative = {path.relative_to(folder): path for path in found}
    return {name.as_posix(): path.read_bytes() for name, path in relative.items() if name.parts[0] != ".git"}


def _write(repo: DataRepo, files: dict[str, bytes]) -> None:
    for name, content in files.items():
        path = repo.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


def test_going_back_is_undone_from_the_commit_saved_before_it(repo: DataRepo, clock: Clock) -> None:
    _write(repo, {"brain/people.md": b"Someone"})
    repo.commit(Area.BRAIN, "add people")
    clock.now += timedelta(hours=1)
    _write(repo, {"brain/people.md": b"Someone else", "files/draft.txt": b"Not committed"})

    left = repo.save()
    repo.go_back(START)
    assert _files(repo.root) == {"brain/people.md": b"Someone"}
    repo.return_to(left)

    assert _files(repo.root) == {"brain/people.md": b"Someone else", "files/draft.txt": b"Not committed"}


def test_a_bundle_brings_the_whole_history_back_but_never_over_another(repo: DataRepo, tmp_path: Path) -> None:
    _write(repo, {"brain/people.md": b"Someone"})
    repo.commit(Area.BRAIN, "add people")
    bundle = tmp_path / "data é.bundle"
    repo.write_bundle(bundle)
    new = DataRepo(tmp_path / "new sérver")
    new.root.mkdir()

    new.restore(bundle)

    assert (_files(new.root), _log(new.root)) == (_files(repo.root), _log(repo.root))
    with pytest.raises(DataRepoError):
        new.restore(bundle)


def test_a_commit_holds_its_area_alone(repo: DataRepo) -> None:
    repo.create()  # a later start changes nothing
    _write(repo, {"skills/triage/SKILL.md": b"Sort", "brain/people.md": b"Someone"})

    assert repo.commit(Area.SKILL, "add triage")
    assert not repo.commit(Area.SCRIPT, "nothing new")

    assert _log(repo.root) == ["skill: add triage", "data: start the history"]
    assert _git(repo.root, "show", "--name-only", "--format=") == ["skills/triage/SKILL.md"]
    assert {path.name for path in repo.root.iterdir()} == {".git", "brain", "skills", "files", "theme", "writing"}


def test_going_back_restores_exactly_the_files_of_that_time(repo: DataRepo, clock: Clock) -> None:
    # The user's own git files change nothing: ignored files are kept, and line endings stay as they are
    then = {
        "brain/.gitignore": b"*.log\n",
        "brain/.gitattributes": b"* text=auto eol=lf\n",
        "brain/day.log": b"one\r\ntwo\r\n",
        "brain/removed later.md": b"r",
    }
    _write(repo, then)
    clock.now = kept_at = START + timedelta(hours=1)
    repo.commit(Area.BRAIN, "first notes")
    (repo.root / "brain/removed later.md").unlink()
    _write(repo, {"brain/day.log": b"changed", "files/plan.md": b"new"})
    clock.now = START + timedelta(hours=2)
    repo.commit(Area.BRAIN, "more notes")
    repo.commit(Area.FILES, "a plan")
    _write(repo, {"theme/draft/theme.css": b"never committed"})
    before = _files(repo.root)

    clock.now = START + timedelta(hours=3)
    repo.go_back(kept_at + timedelta(minutes=30))
    assert _files(repo.root) == then

    # Nothing is lost: the commit before going back holds every file there was, the uncommitted one included
    assert set(_git(repo.root, "ls-tree", "-r", "--name-only", "HEAD~1")) == before.keys()


def test_going_back_before_the_first_commit_is_refused(repo: DataRepo) -> None:
    _write(repo, {"brain/note.md": b"note"})
    with pytest.raises(DataRepoError, match="nothing as old"):
        repo.go_back(START - timedelta(seconds=1))
    assert _files(repo.root) == {"brain/note.md": b"note"}


def test_a_bundle_restores_the_same_history(repo: DataRepo, tmp_path: Path) -> None:
    _write(repo, {"brain/note.md": b"note", "theme/live/theme.css": b"css"})
    repo.commit(Area.BRAIN, "a note")
    repo.commit(Area.THEME, "keep the theme")

    repo.write_bundle(tmp_path / "data é.bundle")
    restored = tmp_path / "restored copy"
    _git(tmp_path, "clone", "--quiet", str(tmp_path / "data é.bundle"), str(restored))

    assert _log(restored, "%H %cI %s") == _log(repo.root, "%H %cI %s")
    assert _files(restored) == _files(repo.root)
    DataRepo(restored).create()  # and Jess goes on from it
    assert len(_log(restored)) == 3


def test_a_git_killed_half_way_blocks_nothing(repo: DataRepo, tmp_path: Path) -> None:
    (repo.root / ".git" / "index.lock").touch()
    _write(repo, {"files/plan.md": b"plan"})
    assert repo.commit(Area.FILES, "a plan")

    bundle = tmp_path / "data é.bundle"
    bundle.with_name(f"{bundle.name}.lock").touch()
    repo.write_bundle(bundle)
    assert bundle.is_file()
