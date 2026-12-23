"""`jess recovery-kit`, `jess rotate-key` and `jess new-vault`: the kit for root alone, and `secrets` running again whatever happened."""

import io
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest
from jess_host.recovery_kit import KIT_FILE, recovery_kit
from jess_host.rotate_key import new_vault, rotate_key
from jess_host.update.command import only_one
from jess_host.update.context import updates_folder
from jess_host.update.ports import Release
from jess_host.update.state import Attempt, Phase, State, Store

KIT = "Jess recovery kit\nVersion 1, from 23/12/2026\n\nVault key: a2V5\n\nCheck code: KXQWPT\n"


class Docker:
    """Compose's answers by the word that tells its commands apart: an exit code and the standard output."""

    def __init__(self, **answers: tuple[int, str]) -> None:
        self.answers = {"exec": (0, KIT)} | answers
        self.ran: list[str] = []
        self.arguments: list[str] = []
        self.given: list[str] = []

    def __call__(self, argv: Sequence[str], given: str) -> subprocess.CompletedProcess[str]:
        verb = argv[argv.index("-f") + 2]
        self.ran.append(verb)
        self.arguments += argv
        self.given.append(given)
        code, stdout = self.answers.get(verb, (0, ""))
        return subprocess.CompletedProcess(argv, code, stdout, "it failed" if code else "")


@pytest.fixture
def root(tmp_path: Path) -> Path:
    root = tmp_path / "srv jéss"
    root.mkdir()
    return root


def test_the_kit_is_printed_kept_for_root_alone_and_given_back_the_next_time(root: Path) -> None:
    docker, out = Docker(), io.StringIO()

    assert recovery_kit(root, out, io.StringIO(), docker) == 0
    assert recovery_kit(root, io.StringIO(), io.StringIO(), docker) == 0

    kept = root / KIT_FILE
    assert (kept.read_text(encoding="utf-8"), kept.stat().st_mode & 0o777) == (KIT, 0o600)
    assert out.getvalue().endswith(KIT)
    assert docker.given == ["", KIT]
    assert "a2V5" not in "".join(docker.arguments)
    assert [path.name for path in root.iterdir()] == [KIT_FILE]


@pytest.mark.parametrize("answer", [(1, ""), (0, "Traceback (most recent call last):\n")])
def test_without_a_kit_the_last_one_stays(root: Path, answer: tuple[int, str]) -> None:
    (root / KIT_FILE).write_text(KIT, encoding="utf-8")
    out = io.StringIO()

    assert recovery_kit(root, out, io.StringIO(), Docker(exec=answer)) == 1
    assert (out.getvalue(), (root / KIT_FILE).read_text(encoding="utf-8")) == ("", KIT)


@pytest.mark.parametrize(
    ("answers", "ran", "code"),
    [
        ({}, ["stop", "run", "up", "exec"], 0),
        ({"run": (1, "")}, ["stop", "run", "up"], 1),
        # Never rotated beside a `secrets` that still runs
        ({"stop": (1, "")}, ["stop", "up"], 1),
        ({"up": (1, "")}, ["stop", "run", "up"], 1),
    ],
    ids=["works", "rotation-fails", "does-not-stop", "does-not-start"],
)
def test_a_rotation_always_starts_secrets_again_and_prints_the_kit_only_once_it_worked(
    root: Path, answers: dict[str, tuple[int, str]], ran: list[str], code: int
) -> None:
    docker, out = Docker(**answers), io.StringIO()

    assert rotate_key(root, out, io.StringIO(), docker) == code
    assert (docker.ran, KIT in out.getvalue()) == (ran, code == 0)


@pytest.mark.parametrize(("answers", "code"), [({}, 0), ({"run": (1, "")}, 1)], ids=["works", "refused"])
def test_a_new_vault_is_asked_of_the_one_shot_and_secrets_starts_again(
    root: Path, answers: dict[str, tuple[int, str]], code: int
) -> None:
    docker = Docker(**answers)

    assert new_vault(root, io.StringIO(), io.StringIO(), docker) == code
    assert docker.ran == ["stop", "run", "up"]
    at = docker.arguments.index("secrets-rotate")
    assert docker.arguments[at + 1 : at + 3] == ["secrets", "new-vault"]


def test_no_rotation_beside_an_update_or_after_an_interrupted_one(root: Path) -> None:
    docker, folder = Docker(), updates_folder(root)
    with only_one(folder):
        assert rotate_key(root, io.StringIO(), io.StringIO(), docker) == 1

    release = Release("0.1.0", "ghcr.io/example/jess@sha256:0")
    attempt = Attempt(release, release, "2026-12-23T10:00:00Z")
    Store(folder, root / "status.json").save(State(phase=Phase.SWITCHING, attempt=attempt))
    assert rotate_key(root, io.StringIO(), io.StringIO(), docker) == 1
    assert docker.ran == []
