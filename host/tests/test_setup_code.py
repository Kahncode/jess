"""`jess setup-code`: the code from the app in the api container, printed with Jess's address."""

import io
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest
from jess_host.setup_code import setup_code


@pytest.mark.parametrize(
    ("returncode", "stdout", "printed"),
    [
        (0, "4F7K-29QM\n", True),
        # Jess isn't running, or answered something that isn't a code
        (1, "", False),
        (0, "Traceback (most recent call last):\n", False),
    ],
)
def test_prints_the_apps_code_under_jess_address(
    tmp_path: Path,
    returncode: int,
    stdout: str,
    printed: bool,  # noqa: FBT001
) -> None:
    root = tmp_path / "srv jéss"
    (root / "config").mkdir(parents=True)
    (root / "config" / ".env").write_text("JESS_ADDRESS=https://jess.example.ts.net\n", encoding="utf-8")
    asked: list[Sequence[str]] = []

    def run(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        asked.append(argv)
        return subprocess.CompletedProcess(argv, returncode, stdout, "")

    out, err = io.StringIO(), io.StringIO()
    code = setup_code(root, out, err, run)

    assert list(asked[0][-7:]) == ["exec", "-T", "api", "python", "-m", "jess", "setup-code"]
    assert Path(asked[0][asked[0].index("--env-file") + 1]) == root / "config" / ".env"
    assert (code, "4F7K-29QM" in out.getvalue(), "https://jess.example.ts.net" in out.getvalue()) == (
        (0, True, True) if printed else (1, False, False)
    )
